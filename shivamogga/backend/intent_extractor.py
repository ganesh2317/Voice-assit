"""
SmartClinic GeoVoice Receptionist - Intent Extraction Engine
Extracts disease, specialization, hospital name, district, state, date, and time preference from natural language.
Uses keyword-based NLP mapping.
"""

import re
from datetime import datetime, timedelta
from disease_specialization_engine import map_disease_to_specialization

# We will import the seed data to dynamically build known districts and hospitals for matching
from seed_data import INDIA_STATES_DISTRICTS, HOSPITALS_DATA

# Specialization aliases mapping common terms to canonical specialization names
SPECIALIZATION_MAP = {
    # Dentist
    "dentist": "Dentist",
    "dental": "Dentist",
    "tooth": "Dentist",
    "teeth": "Dentist",
    # Cardiologist
    "cardiologist": "Cardiologist",
    "cardio": "Cardiologist",
    "heart specialist": "Cardiologist",
    "heart doctor": "Cardiologist",
    # Dermatologist
    "dermatologist": "Dermatologist",
    "skin doctor": "Dermatologist",
    "skin specialist": "Dermatologist",
    # Pediatrician
    "pediatrician": "Pediatrician",
    "child doctor": "Pediatrician",
    "child specialist": "Pediatrician",
    "kids doctor": "Pediatrician",
    "baby doctor": "Pediatrician",
    # Orthopedic
    "orthopedic": "Orthopedic",
    "ortho": "Orthopedic",
    "bone doctor": "Orthopedic",
    # General Physician
    "general physician": "General Physician",
    "general doctor": "General Physician",
    "physician": "General Physician",
    "gp": "General Physician",
    # ENT
    "ent specialist": "ENT Specialist",
    "ent": "ENT Specialist",
    "ear doctor": "ENT Specialist",
    # Ophthalmologist
    "ophthalmologist": "Ophthalmologist",
    "eye doctor": "Ophthalmologist",
    "eye specialist": "Ophthalmologist",
    # Gynecologist
    "gynecologist": "Gynecologist",
    "gynaecologist": "Gynecologist",
    "women doctor": "Gynecologist",
    # Neurologist
    "neurologist": "Neurologist",
    "nerve doctor": "Neurologist",
    "brain doctor": "Neurologist",
}

# Dynamically build known districts and hospitals from seed_data
KNOWN_DISTRICTS = []
for state, data in INDIA_STATES_DISTRICTS.items():
    for dist in data["districts"]:
        KNOWN_DISTRICTS.append((dist["name"].lower(), state))

KNOWN_HOSPITALS = [h["name"].lower() for h in HOSPITALS_DATA]

def extract_specialization_direct(text: str) -> str | None:
    """Extract doctor specialization directly from text."""
    text_lower = text.lower()
    for keyword in sorted(SPECIALIZATION_MAP.keys(), key=len, reverse=True):
        if keyword in text_lower:
            return SPECIALIZATION_MAP[keyword]
    return None

def extract_disease_and_specialization(text: str) -> tuple[str | None, str | None]:
    """
    Tries to find disease first, then map it to specialization.
    If no disease found, tries to find direct specialization mention.
    """
    # 1. Look for phrases like "I have X", "suffering from X", etc.
    disease = None
    text_lower = text.lower()
    
    # We can just run the text against the disease mapper directly
    mapped_spec = map_disease_to_specialization(text_lower)
    if mapped_spec:
        # We assume the entire text acts as the symptom if mapped, 
        # but to be precise we should extract the matching substring.
        # Actually, let's just return the mapped specialization.
        # However, for 'disease' field, we can just save the raw text or try to regex it. 
        # For simplicity, we just use the raw text if mapped_spec was found.
        return text_lower, mapped_spec
        
    # If no symptom mapped, look for direct specialization match:
    spec = extract_specialization_direct(text_lower)
    return None, spec

def extract_hospital_name(text: str) -> str | None:
    """Extract known hospital names from text."""
    text_lower = text.lower()
    
    # Sort hospitals by name length descending to catch longer names first
    for hosp_name in sorted(KNOWN_HOSPITALS, key=len, reverse=True):
        # Allow partial word matching, but better if we require full words
        if hosp_name in text_lower:
            # Return original case from actual data
            for orig in HOSPITALS_DATA:
                if orig["name"].lower() == hosp_name:
                    return orig["name"]
                    
    # Look for "Book XYZ Hospital" generic pattern just in case
    match = re.search(r"book\s+([^ ]+\s+hospital.*)", text_lower)
    if match:
        return match.group(1).title()
        
    return None

def extract_location(text: str) -> tuple[str | None, str | None]:
    """Extract district and state from text."""
    text_lower = text.lower()
    
    for dist_name, state_name in sorted(KNOWN_DISTRICTS, key=lambda x: len(x[0]), reverse=True):
        # Requires space bounding or end of string for safe matching
        if re.search(rf"\b{dist_name}\b", text_lower):
            # District found
            # Capitalize properly based on seed data
            for s, sdata in INDIA_STATES_DISTRICTS.items():
                for d in sdata["districts"]:
                    if d["name"].lower() == dist_name:
                        return d["name"], s
            return dist_name.title(), state_name

    return None, None


def extract_date(text: str) -> str | None:
    """Extract date from text. Returns date string like '2026-03-06'."""
    text_lower = text.lower()
    today = datetime.now()

    if "today" in text_lower:
        return today.strftime("%Y-%m-%d")

    if "tomorrow" in text_lower:
        return (today + timedelta(days=1)).strftime("%Y-%m-%d")

    if "day after tomorrow" in text_lower:
        return (today + timedelta(days=2)).strftime("%Y-%m-%d")

    # Day mapping logic
    day_map = {
        "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6
    }

    for day_name, day_num in day_map.items():
        if day_name in text_lower:
            days_ahead = day_num - today.weekday()
            if "next" in text_lower:
                days_ahead += 7
            if days_ahead <= 0:
                days_ahead += 7
            target = today + timedelta(days=days_ahead)
            return target.strftime("%Y-%m-%d")

    return (today + timedelta(days=1)).strftime("%Y-%m-%d")


def extract_time_preference(text: str) -> str | None:
    """Extract time preference from text."""
    text_lower = text.lower()

    if "morning" in text_lower:
        return "Morning"
    if "afternoon" in text_lower:
        return "Afternoon"
    if "evening" in text_lower:
        return "Evening"
    if "night" in text_lower:
        return "Evening"

    time_match = re.search(r"(\d{1,2})\s*(?::(\d{2}))?\s*(am|pm)", text_lower)
    if time_match:
        hour = int(time_match.group(1))
        minutes = time_match.group(2) or "00"
        ampm = time_match.group(3).upper()
        return f"{hour}:{minutes} {ampm}"

    return None


def extract_intent(text: str, current_district: str = None, current_state: str = None) -> dict:
    """
    Main function to extract intent from voice text.
    Uses context variables like selected state/district if available.
    """
    disease, specialization = extract_disease_and_specialization(text)
    hospital_name = extract_hospital_name(text)
    district, state = extract_location(text)
    
    # If district not found in text, use provided frontend context
    if not district:
        district = current_district
        state = current_state

    return {
        "disease": disease,
        "specialization": specialization,
        "hospital_name": hospital_name,
        "district": district,
        "state": state,
        "date": extract_date(text),
        "time_preference": extract_time_preference(text),
        "raw_text": text,
    }
