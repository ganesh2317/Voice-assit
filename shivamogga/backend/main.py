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
