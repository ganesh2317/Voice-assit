"""
SmartClinic GeoVoice Receptionist - Hospital Matching Engine
Finds the best available hospital based on extracted intent.
Priority: 
1. Exact Hospital Name Match
2. Specialization Match in selected District
3. Rating Highest
4. Nearest Location (Distance check if current lat/lon is provided)
"""

from sqlalchemy.orm import Session
from models import Hospital, District
from math import radians, cos, sin, asin, sqrt

# Haversine distance formula to calculate distance between two lat/lon points
def haversine(lat1, lon1, lat2, lon2):
    """
    Calculate the great circle distance in kilometers between two points 
    on the earth (specified in decimal degrees)
    """
    if None in (lat1, lon1, lat2, lon2):
        return float('inf')

    # Convert decimal degrees to radians 
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])

    # Haversine formula 
    dlon = lon2 - lon1 
    dlat = lat2 - lat1 
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * asin(sqrt(a)) 
    r = 6371 # Radius of earth in kilometers
    return c * r

def find_matching_hospitals(
    db: Session,
    specialization: str | None,
    district: str | None,
    hospital_name: str | None,
    user_lat: float | None = None,
    user_lon: float | None = None,
) -> list[dict]:
    """
    Find matching hospitals with scoring.
    Returns list of dicts with hospital and match_score, sorted by score desc.
    """
    query = db.query(Hospital)
    hospitals = query.all()

    results = []
    for hosp in hospitals:
        score = 0

        # Feature 7: If a specific hospital name is mentioned, give it massive priority
        if hospital_name and hosp.hospital_name.lower() == hospital_name.lower():
            score += 1000

        # Specialization Match (Priority 1 after Name)
        if specialization:
            specs = [s.strip().lower() for s in hosp.specializations.split(",")]
            if specialization.lower() in specs:
                score += 100
            else:
                # If specialization is specified but this hospital doesn't have it,
                # unless name matches exactly, penalize heavily
                if not (hospital_name and hosp.hospital_name.lower() == hospital_name.lower()):
                    continue

        # District Match (Priority 2)
        if district:
            if hosp.district_name.lower() == district.lower():
                score += 50
            elif not hospital_name:
                continue # Strong preference for selected district

        # Rating highest (Priority 3)
        if hosp.rating:
            score += hosp.rating * 5 # 4.5 rating gives 22.5 points

        # Nearest Location (Priority 4)
        if user_lat is not None and user_lon is not None and hosp.latitude and hosp.longitude:
            dist = haversine(user_lat, user_lon, hosp.latitude, hosp.longitude)
            # Inverse score based on distance (closer = higher score, max 20 points)
            if dist < 5:
                score += 20
            elif dist < 10:
                score += 15
            elif dist < 20:
                score += 10
            elif dist < 50:
                score += 5

        if score > 0:
            results.append({
                "hospital": hosp,
                "score": score,
            })

    # Sort primarily by score, then by rating as tie breaker
    results.sort(key=lambda x: (x["score"], x["hospital"].rating), reverse=True)
    return results

def get_best_hospital(
    db: Session,
    specialization: str | None,
    district: str | None,
    hospital_name: str | None,
    user_lat: float | None = None,
    user_lon: float | None = None,
) -> Hospital | None:
    """Get the single best matching hospital."""
    matches = find_matching_hospitals(db, specialization, district, hospital_name, user_lat, user_lon)
    if matches:
        return matches[0]["hospital"]
    return None

def suggest_time_for_appointment(time_preference: str | None) -> str:
    """Suggest a specific time based on patient preference."""
    if time_preference and time_preference.lower() == "morning":
         return "10:30 AM"
    elif time_preference and time_preference.lower() == "afternoon":
        return "2:30 PM"
    elif time_preference and time_preference.lower() == "evening":
        return "6:00 PM"
    else:
        return "5:00 PM"
