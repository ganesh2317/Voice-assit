import React, { useState, useEffect, useRef, useCallback } from 'react';
import { GoogleMap, useJsApiLoader, Marker, InfoWindow } from '@react-google-maps/api';
import './index.css';

// ==========================================
// FEATURE 1 & 8 - USE GOOGLE MAPS LIBRARIES
// @react-google-maps/api & Places API
// ==========================================

// NOTE: Replace this with your actual Google Maps API Key
const GOOGLE_MAPS_API_KEY = "YOUR_GOOGLE_MAPS_API_KEY_HERE";
const libraries = ['places'];

const mapContainerStyle = {
    width: '100%',
    height: '100%'
};

// Default center (India)
const defaultCenter = { lat: 20.5937, lng: 78.9629 };

// FEATURE 7 - DISTRICT CENTER (Coordinates JSON)
const districtCoordinates = {
    "Shivamogga": { lat: 13.9299, lng: 75.5681 },
    "Mysore": { lat: 12.2958, lng: 76.6394 },
    "Bangalore": { lat: 12.9716, lng: 77.5946 },
    "Mumbai": { lat: 19.0760, lng: 72.8777 }
};

export default function GeoVoiceSmartClinic() {
    const { isLoaded, loadError } = useJsApiLoader({
        googleMapsApiKey: GOOGLE_MAPS_API_KEY,
        libraries: libraries,
    });

    const [map, setMap] = useState(null);
    const [district, setDistrict] = useState('');
    const [state, setState] = useState('');

    // Hospital Data & Selected Marker
    const [hospitals, setHospitals] = useState([]);
    const [selectedHospital, setSelectedHospital] = useState(null);

    // Ref to accumulate paginated results without state-closure issues
    const accumulatorRef = useRef([]);

    // Voice State
    const [isListening, setIsListening] = useState(false);
    const recognitionRef = useRef(null);

    const onLoad = useCallback(function callback(mapInstance) {
        setMap(mapInstance);
    }, []);

    const onUnmount = useCallback(function callback() {
        setMap(null);
    }, []);

    // ==========================================
    // FEATURE 1, 2, 3, 5, 6 - PAGINATION & BIG RADIUS
    // Search hospitals inside district using Places API
    // ==========================================
    const fetchHospitalsViaPlaces = (districtLatLng) => {
        if (!map) return;

        // Move map to the district center
        map.panTo(districtLatLng);
        map.setZoom(10); // Zoomed out enough for a 50km radius

        // FEATURE 5 - CLEAR OLD MARKERS
        setHospitals([]);
        accumulatorRef.current = [];

        const service = new window.google.maps.places.PlacesService(map);

        // FEATURE 2 - INCREASE SEARCH RADIUS (50000 = 50km)
        const request = {
            location: districtLatLng,
            radius: 50000,
            type: ['hospital']
        };

        // Callback that handles pagination recursively
        const searchCallback = (results, status, pagination) => {
            if (status === window.google.maps.places.PlacesServiceStatus.OK && results) {

                // Accumulate newly returned results
                accumulatorRef.current = [...accumulatorRef.current, ...results];

                // Update state to show accumulated markers on map
                setHospitals([...accumulatorRef.current]);

                // FEATURE 8 - DEBUG LOG (See how many hospitals returned total)
                console.log(`Google Places API returned: ${accumulatorRef.current.length} hospitals so far`);

                // FEATURE 1 & 3 - USE PLACES PAGINATION
                // Call multiple times to load all pages until hasNextPage is false
                if (pagination && pagination.hasNextPage) {
                    // Google API requires a 2-second timeout before the next page token becomes valid
                    setTimeout(() => {
                        pagination.nextPage();
                    }, 2000);
                } else {
                    console.log(`Finished loading all hospitals. Total: ${accumulatorRef.current.length}`);
                }

            } else {
                console.error("Places API failed or returned zero results:", status);
            }
        };

        service.nearbySearch(request, searchCallback);
    };

    useEffect(() => {
        // FEATURE 6 - AUTO LOAD AFTER DISTRICT SELECT
        if (district && districtCoordinates[district]) {
            const distCoords = districtCoordinates[district];
            fetchHospitalsViaPlaces(distCoords);
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [district, map]); // Triggers when 'district' changes or map loads


    // ==========================================
    // VOICE SEARCH
    // ==========================================
    useEffect(() => {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (SpeechRecognition) {
            recognitionRef.current = new SpeechRecognition();
            recognitionRef.current.lang = 'en-IN';
            recognitionRef.current.continuous = false;

            recognitionRef.current.onresult = (event) => {
                const transcript = event.results[0][0].transcript.toLowerCase();
                handleVoiceSearch(transcript);
                setIsListening(false);
            };

            recognitionRef.current.onerror = () => setIsListening(false);
            recognitionRef.current.onend = () => setIsListening(false);
        }
    }, []);

    const handleVoiceSearch = (text) => {
        let extractedDistrict = "";
        Object.keys(districtCoordinates).forEach((d) => {
            if (text.includes(d.toLowerCase())) {
                extractedDistrict = d;
            }
        });

        if (extractedDistrict) {
            // Moving map to District -> Triggers useEffect auto-load
            setDistrict(extractedDistrict);
        } else {
            alert("Could not identify a known district from your voice. Transcript: " + text);
        }
    };

    const toggleVoice = () => {
        if (!recognitionRef.current) return alert("Browser does not support Speech API.");
        if (isListening) recognitionRef.current.stop();
        else {
            setIsListening(true);
            recognitionRef.current.start();
        }
    };

    // Error / Loading states for Google Maps
    if (loadError) return <div>Error loading maps</div>;
    if (!isLoaded) return <div>Loading Google Maps...</div>;

    return (
        <div className="flex flex-col h-screen bg-gray-50 font-sans">

            {/* Header & Controls */}
            <header className="bg-white shadow p-4 flex justify-between items-center z-10 relative">
                <h1 className="text-2xl font-bold text-red-700">🏥 GeoVoice Google Maps</h1>

                <div className="flex gap-4 items-center">
                    <select
                        className="border p-2 rounded outline-none focus:ring-2 ring-red-500"
                        value={state}
                        onChange={(e) => setState(e.target.value)}
                    >
                        <option value="">-- State --</option>
                        <option value="Karnataka">Karnataka</option>
                        <option value="Maharashtra">Maharashtra</option>
                    </select>

                    {/* District Dropdown - Triggers Auto Load */}
                    <select
                        className="border p-2 rounded outline-none focus:ring-2 ring-red-500"
                        value={district}
                        onChange={(e) => setDistrict(e.target.value)}
                    >
                        <option value="">-- District --</option>
                        <option value="Shivamogga">Shivamogga</option>
                        <option value="Mysore">Mysore</option>
                        <option value="Bangalore">Bangalore</option>
                        <option value="Mumbai">Mumbai</option>
                    </select>

                    <button
                        className={`flex items-center gap-2 px-4 py-2 rounded text-white font-semibold transition ${isListening ? 'bg-red-500 animate-pulse' : 'bg-green-600 hover:bg-green-700'}`}
                        onClick={toggleVoice}
                    >
                        🎙️ {isListening ? 'Listening...' : 'Voice Search'}
                    </button>
                </div>
            </header>

            {/* Map Window */}
            <main className="flex-grow relative z-0">
                <GoogleMap
                    mapContainerStyle={mapContainerStyle}
                    center={defaultCenter}
                    zoom={5}
                    onLoad={onLoad}
                    onUnmount={onUnmount}
                    options={{
                        disableDefaultUI: false,
                        zoomControl: true,
                    }}
                >
                    {/* ==========================================
              FEATURE 4 - SAME COLOR MARKERS 
              ========================================== */}
                    {hospitals.map((place, idx) => (
                        <Marker
                            key={`${place.place_id}-${idx}`}
                            position={place.geometry.location}
                            // STRICT REQUIREMENT: Same color red-dot icon, NO random colors
                            icon={"http://maps.google.com/mapfiles/ms/icons/red-dot.png"}
                            onClick={() => {
                                setSelectedHospital(place);
                                map.panTo(place.geometry.location);
                                map.setZoom(14);
                            }}
                        />
                    ))}

                    {/* InfoWindow Popup */}
                    {selectedHospital && (
                        <InfoWindow
                            position={selectedHospital.geometry.location}
                            onCloseClick={() => setSelectedHospital(null)}
                        >
                            <div className="p-2 max-w-xs">
                                {/* Hospital Name */}
                                <h3 className="text-md font-bold text-gray-900 mb-1">
                                    {selectedHospital.name}
                                </h3>

                                {/* Address */}
                                <p className="text-sm text-gray-700 mb-1">
                                    📍 {selectedHospital.vicinity || selectedHospital.formatted_address}
                                </p>

                                {/* Rating */}
                                {selectedHospital.rating && (
                                    <p className="text-sm text-yellow-600 font-bold mb-3">
                                        ⭐ Rating: {selectedHospital.rating} / 5.0
                                    </p>
                                )}

                                {/* Book Button */}
                                <button
                                    className="w-full bg-red-600 hover:bg-red-700 text-white font-bold py-1.5 px-3 rounded text-sm transition"
                                    onClick={() => alert(`Booking confirmed for ${selectedHospital.name} via Voice AI Pipeline.`)}
                                >
                                    Book Now
                                </button>
                            </div>
                        </InfoWindow>
                    )}

                </GoogleMap>
            </main>

        </div>
    );
}
