"""
SmartClinic GeoVoice Receptionist - FastAPI Backend
Main application with all API endpoints for India map + voice integration.
"""

from fastapi import FastAPI, Depends, HTTPException, status, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from typing import List, Optional
import os

from database import engine, get_db, Base
from models import State, District, Hospital, Appointment, Receptionist
from schemas import (
    StateOut, DistrictOut, 
    HospitalCreate, HospitalUpdate, HospitalOut, HospitalMapOut,
    AppointmentCreate, AppointmentOut,
    ReceptionistCreate, ReceptionistLogin, TokenOut, ReceptionistOut,
    VoiceTextInput, VoiceBookingResponse, ExtractedIntent,
)
from auth import (
    hash_password, verify_password, create_access_token,
    get_current_receptionist,
)
from intent_extractor import extract_intent
from hospital_matcher import get_best_hospital, find_matching_hospitals, suggest_time_for_appointment
from email_service import send_appointment_email
from seed_data import seed_states_districts, seed_hospitals

# Create tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="SmartClinic GeoVoice Receptionist",
    description="AI-powered map+voice receptionist for booking Indian hospital appointments",
    version="2.0.0",
)

# CORS config
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
#  SEED DATA
# ============================================================

def seed_db(db: Session):
    """Seed map data, hospitals, and an admin user."""
    seed_states_districts(db, State, District)
    seed_hospitals(db, State, District, Hospital)

    if db.query(Receptionist).count() == 0:
        default_receptionist = Receptionist(
            name="Admin",
            email="admin@smartclinic.geo",
            hashed_password=hash_password("admin123"),
        )
        db.add(default_receptionist)
        db.commit()
        print("[SEED] Created default receptionist: admin@smartclinic.geo / admin123")


@app.on_event("startup")
def startup():
    db = next(get_db())
    seed_db(db)
    db.close()


# ============================================================
#  SYSTEM
# ============================================================

@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "SmartClinic GeoVoice Engine"}


# ============================================================
#  AUTH ROUTES
# ============================================================

@app.post("/api/auth/register", response_model=TokenOut)
def register(data: ReceptionistCreate, db: Session = Depends(get_db)):
    existing = db.query(Receptionist).filter(Receptionist.email == data.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    receptionist = Receptionist(
        name=data.name,
        email=data.email,
        hashed_password=hash_password(data.password),
    )
    db.add(receptionist)
    db.commit()
    db.refresh(receptionist)

    token = create_access_token({"sub": receptionist.email})
    return {
        "access_token": token,
        "token_type": "bearer",
        "receptionist": receptionist,
    }


@app.post("/api/auth/login", response_model=TokenOut)
def login(data: ReceptionistLogin, db: Session = Depends(get_db)):
    receptionist = db.query(Receptionist).filter(Receptionist.email == data.email).first()
    if not receptionist or not verify_password(data.password, receptionist.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_access_token({"sub": receptionist.email})
    return {
        "access_token": token,
        "token_type": "bearer",
        "receptionist": receptionist,
    }

@app.get("/api/auth/me", response_model=ReceptionistOut)
def get_me(receptionist=Depends(get_current_receptionist)):
    return receptionist


# ============================================================
#  MAP GEO DATA ROUTES
# ============================================================

@app.get("/api/states", response_model=List[StateOut])
def list_states(db: Session = Depends(get_db)):
    """Get all supported Indian states."""
    return db.query(State).order_by(State.state_name.asc()).all()


@app.get("/api/states/{state_id}/districts", response_model=List[DistrictOut])
def list_districts(state_id: int, db: Session = Depends(get_db)):
    """Get districts for a selected state."""
    return db.query(District).filter(District.state_id == state_id).order_by(District.district_name.asc()).all()


@app.get("/api/districts", response_model=List[DistrictOut])
def all_districts(db: Session = Depends(get_db)):
    """Get all districts."""
    return db.query(District).order_by(District.district_name.asc()).all()


# ============================================================
#  HOSPITAL ROUTES
# ============================================================

@app.get("/hospitals", response_model=List[HospitalMapOut])
def list_react_hospitals(
    state: Optional[str] = None,
    district: Optional[str] = None,
    specialization: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Exact Match API for the requested React app map interface.
    Returns: name, lat, lng, specialization, rating
    """
    query = db.query(Hospital)
    if state:
        query = query.filter(Hospital.state_name.ilike(state))
    if district:
        query = query.filter(Hospital.district_name.ilike(district))
    
    hospitals = query.all()
    
    # Filter specialization natively
    if specialization:
        filtered = []
        for h in hospitals:
            specs = [s.strip().lower() for s in h.specializations.split(",")]
            if specialization.lower() in specs:
                filtered.append(h)
        hospitals = filtered

    results = []
    for h in hospitals:
        # Provide the top specialization or the matching one
        display_spec = specialization.title() if specialization else h.specializations.split(",")[0].strip()
        results.append({
            "name": h.hospital_name,
            "lat": float(h.latitude) if h.latitude else 0.0,
            "lng": float(h.longitude) if h.longitude else 0.0,
            "specialization": display_spec,
            "rating": h.rating or 4.0
        })
    return results


@app.get("/api/hospitals", response_model=List[HospitalOut])
def list_hospitals(
    district_name: Optional[str] = None, 
    specialization: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Filter hospitals by district and/or specialization."""
    query = db.query(Hospital)
    if district_name:
        query = query.filter(Hospital.district_name == district_name)
    
    hospitals = query.all()
    
    # Filter specialization manually to handle comma-separated
    if specialization:
        filtered = []
        for h in hospitals:
            specs = [s.strip().lower() for s in h.specializations.split(",")]
            if specialization.lower() in specs:
                filtered.append(h)
        return filtered
        
    return hospitals


@app.post("/api/hospitals", response_model=HospitalOut)
def create_hospital(
    data: HospitalCreate,
    db: Session = Depends(get_db),
    _=Depends(get_current_receptionist),
):
    hospital = Hospital(**data.model_dump())
    db.add(hospital)
    db.commit()
    db.refresh(hospital)
    return hospital


@app.delete("/api/hospitals/{hospital_id}")
def delete_hospital(
    hospital_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_receptionist),
):
    hospital = db.query(Hospital).filter(Hospital.hospital_id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    db.delete(hospital)
    db.commit()
    return {"message": "Hospital deleted successfully"}


# ============================================================
#  APPOINTMENT ROUTES
# ============================================================

@app.get("/api/appointments", response_model=List[AppointmentOut])
def list_appointments(db: Session = Depends(get_db)):
    return db.query(Appointment).order_by(Appointment.created_at.desc()).all()


@app.post("/api/appointments", response_model=AppointmentOut)
def create_appointment(data: AppointmentCreate, db: Session = Depends(get_db)):
    hospital = db.query(Hospital).filter(Hospital.hospital_id == data.hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    appointment = Appointment(**data.model_dump(), status="confirmed")
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    return appointment


@app.put("/api/appointments/{appointment_id}/cancel", response_model=AppointmentOut)
def cancel_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_receptionist),
):
    appointment = db.query(Appointment).filter(
        Appointment.appointment_id == appointment_id
    ).first()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")

    appointment.status = "cancelled"
    db.commit()
    db.refresh(appointment)
    return appointment


@app.delete("/api/appointments/{appointment_id}")
def delete_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_receptionist),
):
    appointment = db.query(Appointment).filter(
        Appointment.appointment_id == appointment_id
    ).first()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")
    db.delete(appointment)
    db.commit()
    return {"message": "Appointment deleted successfully"}


# ============================================================
#  VOICE / AI BOOKING ENGINE ROUTES
# ============================================================

@app.post("/api/voice/book", response_model=VoiceBookingResponse)
def voice_book_appointment(data: VoiceTextInput, db: Session = Depends(get_db)):
    """
    Core Voice Booking endpoint.
    Processes NLP Intent -> Disease Mapper -> Hospital Matcher -> Booking
    """
    # 1. Analyze intent (Pass frontend context to fill gaps)
    intent_data = extract_intent(data.text, current_district=data.district, current_state=data.state)
    intent = ExtractedIntent(**intent_data)

    if not intent.specialization and not intent.hospital_name:
        return VoiceBookingResponse(
            success=False,
            message="I couldn't identify the disease, specialization, or hospital name from your request. "
                    "Please tell me your symptoms (like chest pain), the doctor type, or the hospital name.",
            intent=intent,
        )

    if not intent.district:
        return VoiceBookingResponse(
            success=False,
            message="I couldn't identify a location. Please mention a district or select one from the dropdown.",
            intent=intent,
        )

    # 2. Find Best Matched Hospital
    hospital = get_best_hospital(
        db,
        specialization=intent.specialization,
        district=intent.district,
        hospital_name=intent.hospital_name,
    )

    if not hospital:
        msg = f"Sorry, I couldn't find a hospital in {intent.district} "
        if intent.hospital_name:
            msg += f"named {intent.hospital_name}."
        elif intent.specialization:
            msg += f"with a {intent.specialization} department."
            
        return VoiceBookingResponse(
            success=False,
            message=msg + " Please try selecting a different location.",
            intent=intent,
        )

    # 3. Schedule Appointment Context
    appointment_time = suggest_time_for_appointment(intent.time_preference)
    appointment_date = intent.date or datetime.now().strftime("%Y-%m-%d")

    # 4. Formally Insert Appointment into DB
    appointment = Appointment(
        patient_name=data.patient_name or "Voice User",
        patient_phone=data.patient_phone,
        patient_email=data.patient_email,
        hospital_id=hospital.hospital_id,
        specialization=intent.specialization,
        date=appointment_date,
        time=appointment_time,
        status="confirmed",
        notes=f"Voice Intent: {data.text} | Symptom/Disease: {intent.disease}",
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)

    # 5. Email Notifications (Async-like simulation via Exception trap)
    try:
        receptionists = db.query(Receptionist).all()
        for r in receptionists:
            send_appointment_email(
                to_email=r.email,
                hospital_name=hospital.hospital_name,
                specialization=intent.specialization,
                patient_name=appointment.patient_name,
                date=appointment_date,
                time=appointment_time,
                district=hospital.district_name,
            )
    except Exception as e:
        print(f"[WARN] Email send failed: {e}")

    # 6. Response Builder for TTS (Text to Speech)
    from datetime import datetime as dt
    try:
        date_obj = dt.strptime(appointment_date, "%Y-%m-%d")
        date_display = date_obj.strftime("%B %d, %Y")
    except Exception:
        date_display = appointment_date

    spec_msg = f"with a {intent.specialization}" if intent.specialization else ""
    
    # E.g. "Appointment booked in Apollo Hospital Bangalore with Cardiologist tomorrow at 6 PM"
    message = (
        f"Appointment booked in {hospital.hospital_name} in {hospital.district_name} "
        f"{spec_msg} on {date_display} at {appointment_time}."
    )

    return VoiceBookingResponse(
        success=True,
        message=message,
        intent=intent,
        matched_hospital=hospital,
        appointment=appointment,
    )


@app.post("/api/voice/analyze", response_model=VoiceBookingResponse)
def analyze_voice_text(data: VoiceTextInput, db: Session = Depends(get_db)):
    """Analyze text and show best matches WITHOUT booking - map pin dropping preview."""
    
    intent_data = extract_intent(data.text, current_district=data.district, current_state=data.state)
    intent = ExtractedIntent(**intent_data)

    matches = find_matching_hospitals(
        db,
        specialization=intent.specialization,
        district=intent.district,
        hospital_name=intent.hospital_name,
    )
    
    # Top 5 matches list conversion
    matched_hospitals = [m["hospital"] for m in matches[:5]]

    return VoiceBookingResponse(
        success=True,
        message="Analyzed query successfully",
        intent=intent,
        matched_hospital=matched_hospitals[0] if matched_hospitals else None,
        all_matches=matched_hospitals
    )

from pydantic import BaseModel
from typing import List, Dict

class ChatMessage(BaseModel):
    role: str  # 'user' or 'ai'
    text: str

class ChatRequest(BaseModel):
    hospital_name: str
    message: str
    history: List[ChatMessage] = []

from disease_specialization_engine import map_disease_to_specialization, DISEASE_TO_SPECIALIZATION

DETAILED_ADVICE = {
    "Cardiologist": "You should avoid physical exertion and sit down immediately. A cardiologist can perform an ECG, echocardiogram and prescribe medication. At {hospital}, their cardiology department is equipped to see you urgently.",
    "General Physician": "A general physician will examine your vital signs, prescribe medication and advise on further tests. At {hospital}, their GP department can see you today.",
    "Dentist": "The dental pain you are describing can be caused by a cavity or infected tooth. A dentist can take an X-ray and provide immediate relief. At {hospital}, they have a dental unit.",
    "Dermatologist": "Skin conditions can be treated with topical or oral medication. The dermatologists at {hospital} can diagnose and prescribe the right treatment for you.",
    "Orthopedic": "If you have a bone or joint injury, it is important not to put weight on it. The orthopedic department at {hospital} has specialist surgeons and physiotherapy available.",
    "ENT Specialist": "ENT issues like throat pain, sinus or ear ache can be quickly diagnosed. Our ENT specialists at {hospital} will use an endoscope and prescribe the right treatment.",
    "Ophthalmologist": "Eye problems need to be checked promptly to avoid complications. The ophthalmology unit at {hospital} has slit lamp examination and visual field tests available.",
    "Gynecologist": "Our gynecologists at {hospital} are experienced in all women's health issues and can see you as soon as possible.",
    "Neurologist": "Neurological symptoms like severe headaches, vision changes or weakness can be serious. The neurology team at {hospital} has MRI and CT scan facilities available.",
    "Pediatrician": "Children should be seen promptly when unwell. The pediatric department at {hospital} has dedicated child specialists and a friendly environment.",
    "Oncologist": "We understand this is a stressful time. The oncology department at {hospital} can arrange a specialist consultation and imaging scan at the earliest available time.",
}

EMERGENCY_SYMPTOMS = ["heart attack", "stroke", "seizure", "unconscious", "stop breathing", "paralysis", "severe bleeding", "chest pain"]

def build_smart_response(hospital_name: str, user_message: str, history: List[ChatMessage]) -> str:
    msg_lower = user_message.lower()
    
    # Check if this is an emergency
    for symptom in EMERGENCY_SYMPTOMS:
        if symptom in msg_lower:
            return f"This sounds like an emergency! Please call 108 immediately or head to the emergency ward at {hospital_name} right away. Don't wait — every second counts. Do you need me to guide you on what to do while you wait for help?"
    
    # Book appointment follow-up
    if any(word in msg_lower for word in ["book", "appointment", "when", "schedule", "available", "slot"]):
        return f"Of course! I can book you an appointment at {hospital_name}. Our next available slot is tomorrow at 10 AM. Shall I confirm the booking for you? If yes, please tell me your name."
    
    # Confirm booking if they gave a name (last AI message was about booking)
    if history and "shall i confirm" in history[-1].text.lower():
        return f"Perfect! Your appointment at {hospital_name} has been noted. Please arrive 15 minutes early and bring any previous medical reports. Is there anything else I can help you with?"
    
    # Closing / satisfied
    if any(word in msg_lower for word in ["thank", "ok", "okay", "great", "good", "bye", "bye bye", "no", "nothing"]):
        return f"You are most welcome! Please take care of yourself and do visit {hospital_name} at the earliest. Wishing you a speedy recovery. Goodbye!"
    
    # Detect disease / symptom from the message
    specialization = map_disease_to_specialization(msg_lower)
    
    if specialization:
        template = DETAILED_ADVICE.get(specialization, "Our specialists at {hospital} will be able to help you with proper diagnosis and treatment.")
        advice = template.replace("{hospital}", hospital_name)
        return f"I understand you are experiencing {user_message}. Based on your symptoms, you should see a {specialization}. {advice}. Would you like me to book an appointment?"
    
    # Conversation history — follow up on last response
    if len(history) >= 2:
        last_user = next((m.text for m in reversed(history) if m.role == 'user'), None)
        if last_user and last_user != user_message:
            return f"I hear you. Could you please describe your symptoms a little more specifically? For example, where exactly is the pain, how long have you had it, and how severe is it on a scale of 1 to 10? This will help me connect you with the right specialist at {hospital_name}."
    
    # Default conversational fallback (NOT the same message every time)
    return f"Thank you for sharing that. At {hospital_name}, we have specialists across all departments including Cardiology, Orthopedics, Neurology, Pediatrics and more. Can you tell me your exact symptom — for example, chest pain, fever, or joint pain — so I can guide you to the right doctor?"


@app.post("/api/voice/chat")
async def hospital_voice_chat(data: ChatRequest):
    """
    Intelligent conversational AI receptionist for a specific hospital.
    Analyzes user messages using the existing NLP/disease engine.
    Falls back to smart rule-based conversation if Groq API key is not set.
    """
    import os
    api_key = os.getenv("GROQ_API_KEY", "")
    
    # Try Groq first (if configured)
    if api_key and not api_key.startswith("gsk_..."):
        try:
            from groq import Groq
            client = Groq(api_key=api_key)
            system_prompt = f"You are an empathetic, highly efficient, human-like voice AI receptionist for {data.hospital_name}. A patient is calling to discuss their medical problem before booking. Keep responses VERY concise (1-2 sentences) as they will be spoken aloud. Be comforting, helpful and medically knowledgeable."
            conversation = [{"role": "system", "content": system_prompt}]
            for msg in data.history:
                conversation.append({"role": "user" if msg.role == "user" else "assistant", "content": msg.text})
            conversation.append({"role": "user", "content": data.message})
            
            completion = client.chat.completions.create(messages=conversation, model="llama3-8b-8192", temperature=0.7, max_tokens=150)
            return {"response": completion.choices[0].message.content}
        except Exception as e:
            print(f"Groq error: {e}")
    
    # Smart rule-based response (no API key needed)
    reply = build_smart_response(data.hospital_name, data.message, data.history)
    return {"response": reply}

# ============================================================
#  STATS ROUTE (Dashboard)
# ============================================================

@app.get("/api/stats")
def get_stats(db: Session = Depends(get_db)):
    total_hospitals = db.query(Hospital).count()
    total_appointments = db.query(Appointment).count()
    confirmed = db.query(Appointment).filter(Appointment.status == "confirmed").count()
    cancelled = db.query(Appointment).filter(Appointment.status == "cancelled").count()

    return {
        "total_hospitals": total_hospitals,
        "total_appointments": total_appointments,
        "confirmed_appointments": confirmed,
        "cancelled_appointments": cancelled,
    }

# ============================================================
#  SERVE FRONTEND
# ============================================================

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
STATIC_DIR = os.path.join(FRONTEND_DIR, "static")

if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/{path:path}")
def serve_index(path: str):
    if path.startswith("api/") or path.startswith("static/"):
        raise HTTPException(status_code=404)
        
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_path):
         return FileResponse(index_path)
    return {"error": "Frontend not found"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
