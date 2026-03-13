import React, { useState, useEffect, useRef } from 'react';
import { MapContainer, TileLayer, Marker, Popup, useMap } from 'react-leaflet';
import L from 'leaflet';
import axios from 'axios';
import 'leaflet/dist/leaflet.css';
import './index.css';
import VoiceAssistant from './VoiceAssistant';

// Futuristic Glowing Red Maker for Hospitals
const HospitalGlowingIcon = L.divIcon({
    className: 'custom-div-icon',
    html: "<div class='red-glow-marker w-4 h-4'></div>",
    iconSize: [16, 16],
    iconAnchor: [8, 8]
});

// Glowing Cyan Marker for 'You Are Here'
const YouAreHereIcon = L.divIcon({
    className: 'custom-div-icon',
    html: "<div class='cyan-glow-marker w-5 h-5'></div>",
    iconSize: [20, 20],
    iconAnchor: [10, 10]
});

// Custom Marker component
const HospitalMarker = ({ data, onSelectHospital }) => {
    return (
        <Marker position={[data.lat, data.lng]} icon={HospitalGlowingIcon}>
            <Popup>
                <div className="p-2 min-w-[200px] text-white">
                    <h3 className="text-lg font-bold text-[#00f3ff]">{data.name}</h3>
                    <p className="text-sm font-semibold text-[#b026ff] mt-1">🩺 {data.specialization}</p>
                    {data.rating && <p className="text-sm text-yellow-500 mt-1">⭐ Rating: {data.rating}/5.0</p>}
                    <button
                        className="mt-3 w-full bg-[#00f3ff] bg-opacity-20 hover:bg-opacity-40 border border-[#00f3ff] text-[#00f3ff] font-bold py-2 px-4 rounded transition"
                        onClick={() => onSelectHospital(data.name)}
                    >
                        INITIATE BOOKING
                    </button>
                </div>
            </Popup>
        </Marker>
    );
};

// Component to handle map view updates natively within Leaflet context
const MapController = ({ center }) => {
    const map = useMap();
    useEffect(() => {
        if (center && center.length === 2 && center[0] !== 0) {
            map.flyTo(center, 12, { animate: true, duration: 1.5 });
        }
    }, [center, map]);
    return null;
};

const App = () => {
    const [hospitals, setHospitals] = useState([]);
    const [liveHospitals, setLiveHospitals] = useState([]); // OSM data
    const [district, setDistrict] = useState('');
    const [state, setState] = useState('');
    const [mapCenter, setMapCenter] = useState([20.5937, 78.9629]); // Default India
    const [selectedHospital, setSelectedHospital] = useState(null); // Triggers VoiceAssistant Modal

    // Voice Logs
    const [transcript, setTranscript] = useState('');
    const [aiIntent, setAiIntent] = useState(null);

    const [isListening, setIsListening] = useState(false);
    const recognitionRef = useRef(null);

    const fetchHospitals = async (selectedState, selectedDistrict) => {
        try {
            let url = `http://localhost:8000/hospitals?`;
            if (selectedState) url += `state=${selectedState}&`;
            if (selectedDistrict) url += `district=${selectedDistrict}`;

            const response = await axios.get(url);
            const data = response.data;
            setHospitals(data);

            if (data.length > 0) {
                const bestMatched = data.sort((a, b) => b.rating - a.rating)[0];
                setMapCenter([bestMatched.lat, bestMatched.lng]);
                fetchLiveOSMHospitals(bestMatched.lat, bestMatched.lng, "");
            }
        } catch (error) {
            console.error("Error fetching hospitals:", error);
        }
    };

    const fetchLiveOSMHospitals = async (lat, lng, specialization) => {
        try {
            // Overpass query for hospitals around 20km radius
            const query = `
                [out:json];
                (
                  node["amenity"="hospital"](around:20000,${lat},${lng});
                  node["amenity"="clinic"](around:20000,${lat},${lng});
                  node["healthcare"="doctor"](around:20000,${lat},${lng});
                );
                out body;
            `;
            const encodedQuery = encodeURIComponent(query);
            const response = await axios.get(`https://overpass-api.de/api/interpreter?data=${encodedQuery}`);

            if (response.data && response.data.elements) {
                const liveData = response.data.elements.map(el => ({
                    id: el.id,
                    lat: el.lat,
                    lng: el.lon,
                    name: el.tags?.name || "Local Medical Center",
                    specialization: specialization || el.tags?.healthcare || "General Medicine",
                    rating: null, // Live hospitals won't have ratings in this context
                })).filter(h => h.name !== "Local Medical Center"); // Filter unnameds to avoid clutter

                // Limit to 50 results to prevent map lag
                setLiveHospitals(liveData.slice(0, 50));
            }
        } catch (error) {
            console.error("OSM Live data fetch error:", error);
        }
    };

    useEffect(() => {
        if (district) {
            fetchHospitals(state, district);
        }
    }, [district, state]);

    // Voice Search Setup
    useEffect(() => {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (SpeechRecognition) {
            recognitionRef.current = new SpeechRecognition();
            recognitionRef.current.lang = 'en-IN';
            recognitionRef.current.continuous = false;

            recognitionRef.current.onresult = async (event) => {
                const text = event.results[0][0].transcript;
                setTranscript(text);
                handleVoiceCommand(text);
                setIsListening(false);
            };

            recognitionRef.current.onerror = () => setIsListening(false);
            recognitionRef.current.onend = () => setIsListening(false);
        }
    }, [district, state]);

    const handleVoiceCommand = async (text) => {
        // 1. Send it to the FastAPI backend AI
        try {
            const payload = {
                text: text,
                district: district || "",
                state: state || "",
                patient_name: "Voice UI User"
            };

            // Calling the NLP / book engine endpoint
            const aiResp = await axios.post("http://localhost:8000/api/voice/analyze", payload);

            if (aiResp.data && aiResp.data.success) {
                // We got an intent!
                const intent = aiResp.data.intent;
                setAiIntent(intent);

                let voiceDist = intent.district || district;

                // Fetch our DB hospitals
                let url = `http://localhost:8000/hospitals?district=${voiceDist}`;
                if (intent.specialization) url += `&specialization=${intent.specialization}`;

                const resp = await axios.get(url);
                setHospitals(resp.data);

                if (resp.data.length > 0) {
                    setDistrict(voiceDist);
                    const target = resp.data[0];
                    setMapCenter([target.lat, target.lng]);
                    // Also fetch live hospitals using the AI AI intent (specialization)
                    fetchLiveOSMHospitals(target.lat, target.lng, intent.specialization);
                } else {
                    // Even if DB lacks it, default mapCenter and use OSM!
                    if (mapCenter[0] !== 20.5937) {
                        fetchLiveOSMHospitals(mapCenter[0], mapCenter[1], intent.specialization);
                    }
                }
            } else {
                setAiIntent({ disease: "Unknown", specialization: "General", district: district });
            }
        } catch (e) {
            console.error("AI NLP Error:", e);
            setAiIntent({ disease: "Error analyzing", specialization: "Network Error" });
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

    const allHospitals = [...hospitals, ...liveHospitals];

    return (
        <div className="relative w-full h-screen bg-[#050b14] font-sans overflow-hidden">

            {/* FULLSCREEN DARK MAP */}
            <div className="absolute inset-0 z-0">
                <MapContainer center={mapCenter} zoom={5} style={{ height: '100%', width: '100%' }} zoomControl={false}>
                    {/* CARTO DB Dark Matter TileLayer for Cyberpunk/Tactical feel */}
                    <TileLayer
                        attribution='&copy; <a href="https://carto.com/">CartoDB</a> | Live Data via OSM'
                        url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
                    />
                    <MapController center={mapCenter} />

                    {/* Show Hospitals (Live OSM + DB) */}
                    {allHospitals.map((h, i) => (
                        <HospitalMarker
                            key={h.id || h.hospital_id || i}
                            data={h}
                            onSelectHospital={setSelectedHospital}
                        />
                    ))}

                    {/* Show You Are Here custom glowing marker at center if zoomed in */}
                    {(hospitals.length > 0 || liveHospitals.length > 0) && (
                        <Marker position={mapCenter} icon={YouAreHereIcon}>
                            <Popup>You Are Here (Focus Area)</Popup>
                        </Marker>
                    )}
                </MapContainer>
            </div>

            {/* HUD OVERLAYS */}

            {/* Top Left Panel */}
            <div className="absolute top-6 left-6 z-10 w-80 space-y-4">
                <div className="hud-panel p-5">
                    <div className="hud-panel-header">SYSTEM ALERT: HYPERLOCAL BOOKING</div>
                    <p className="text-xs text-gray-400 mb-4 tracking-wide leading-relaxed">
                        Identify and secure vital medical infrastructure. Input coordinates to maintain system integrity.
                    </p>

                    <div className="space-y-3 mb-4">
                        <select
                            className="w-full bg-transparent border border-[rgba(0,243,255,0.3)] text-white text-sm p-2 rounded outline-none focus:border-[#00f3ff] transition"
                            value={state}
                            onChange={(e) => setState(e.target.value)}
                        >
                            <option value="" className="bg-[#050b14]">-- Select State Sector --</option>
                            <option value="Karnataka" className="bg-[#050b14]">Sector: Karnataka</option>
                            <option value="Maharashtra" className="bg-[#050b14]">Sector: Maharashtra</option>
                        </select>

                        <select
                            className="w-full bg-transparent border border-[rgba(0,243,255,0.3)] text-white text-sm p-2 rounded outline-none focus:border-[#00f3ff] transition"
                            value={district}
                            onChange={(e) => setDistrict(e.target.value)}
                        >
                            <option value="" className="bg-[#050b14]">-- Select District Grid --</option>
                            <option value="Mysore" className="bg-[#050b14]">Grid: Mysore</option>
                            <option value="Bangalore Urban" className="bg-[#050b14]">Grid: Bangalore</option>
                            <option value="Mumbai Suburban" className="bg-[#050b14]">Grid: Mumbai</option>
                        </select>
                    </div>

                    <button
                        onClick={toggleVoice}
                        className="hud-btn w-full justify-center text-sm"
                    >
                        <span className="text-lg">⊕</span> INITIATE VOICE COMMAND
                    </button>
                </div>

                {/* AI / Voice Transcription Panel */}
                {(transcript || aiIntent) && (
                    <div className="hud-panel p-4 animate-fade-in border-l-4 border-l-[#b026ff]">
                        <div className="hud-panel-header text-[#b026ff] mb-2">AI LOG FEED</div>
                        <div className="text-xs space-y-2">
                            <p><span className="text-gray-400">INPUT:</span> "{transcript || '...'}"</p>
                            {aiIntent && (
                                <div className="p-2 mt-2 bg-black bg-opacity-30 rounded border border-[#b026ff]/30">
                                    <p><strong className="text-[#00f3ff]">DETECTED INTENT:</strong></p>
                                    <ul className="mt-1 space-y-1 pl-2 border-l-2 border-[#00f3ff]/50">
                                        <li>Disease: {aiIntent.disease || 'General'}</li>
                                        <li>Specialization: {aiIntent.specialization || 'Any'}</li>
                                        <li>Location: {aiIntent.district || 'Current Grid'}</li>
                                    </ul>
                                </div>
                            )}
                        </div>
                    </div>
                )}
            </div>

            {/* Top Right Panel */}
            <div className="absolute top-6 right-6 z-10 w-72">
                <div className="hud-panel p-5">
                    <div className="hud-panel-header text-[#b026ff]">HOSPITAL MATCHES</div>

                    <div className="flex justify-between items-end mt-4">
                        <div className="text-center">
                            <div className="text-3xl font-bold text-white drop-shadow-[0_0_8px_rgba(255,255,255,0.8)]">
                                {allHospitals.length}
                            </div>
                            <div className="text-[10px] text-gray-400 uppercase tracking-widest mt-1">Live Nodes</div>
                        </div>
                        <div className="text-center">
                            <div className="text-3xl font-bold text-white drop-shadow-[0_0_8px_rgba(255,255,255,0.8)]">
                                {hospitals.length > 0 ? (hospitals.sort((a, b) => b.rating - a.rating)[0].rating).toFixed(1) : 'Live'}
                            </div>
                            <div className="text-[10px] text-gray-400 uppercase tracking-widest mt-1">Max Rating</div>
                        </div>
                    </div>
                </div>
            </div>

            {/* Bottom Floating Voice Button */}
            <div className="absolute bottom-10 left-1/2 transform -translate-x-1/2 z-20 flex flex-col items-center">
                <button
                    onClick={toggleVoice}
                    className={`voice-hud-btn ${isListening ? 'listening' : ''}`}
                    title="Press to Speak"
                >
                    🎙️
                </button>
                {isListening && (
                    <div className="mt-4 text-[#ff2a2a] text-xs font-bold tracking-widest uppercase animate-pulse">
                        Awaiting Audio Input...
                    </div>
                )}
            </div>

            {/* AI Voice Assistant Conversational Overlay */}
            {selectedHospital && (
                <VoiceAssistant
                    hospitalName={selectedHospital}
                    onClose={() => setSelectedHospital(null)}
                />
            )}

        </div>
    );
};

export default App;
