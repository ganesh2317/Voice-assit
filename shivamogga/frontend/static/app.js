/* ============================================================
   SmartClinic GeoVoice - Frontend JavaScript
   Integration with Leaflet Maps, Web Speech API, and FastAPI
   ============================================================ */

const API_BASE = window.location.origin + '/api';

// ============ STATE ============
let authToken = localStorage.getItem('smartclinic_token');
let currentUser = null;
let isListening = false;
let recognition = null;
let map = null;
let mapMarkers = [];

let statesData = [];
let districtsData = [];
let currentSelectedState = null;
let currentSelectedDistrict = null;

// ============ INITIALIZATION ============
document.addEventListener('DOMContentLoaded', () => {
    initSpeechRecognition();
    initMap();
    loadStates();
    loadAllHospitals();
    checkAuth();
    updateNavForAuth();
});

// ============ NAVIGATION ============
function showPage(pageId) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));

    const page = document.getElementById(pageId);
    if (page) page.classList.add('active');

    document.querySelectorAll('.nav-link').forEach(link => link.classList.remove('active'));
    const navLink = document.getElementById('nav-' + pageId.replace('-page', ''));
    if (navLink) navLink.classList.add('active');

    if (pageId === 'dashboard') loadDashboard();
    if (pageId === 'hospitals-page') loadAllHospitals();

    // Resize map if booking page shown (Leaflet glitch fix)
    if (pageId === 'booking' && map) {
        setTimeout(() => { map.invalidateSize(); }, 200);
    }

    window.scrollTo({ top: 0, behavior: 'smooth' });
}

function toggleMobileMenu() {
    document.getElementById('mobile-menu').classList.toggle('open');
}

function updateNavForAuth() {
    const loginLink = document.getElementById('nav-login');
    if (authToken && currentUser) {
        loginLink.textContent = 'Admin Portal';
        loginLink.onclick = (e) => { e.preventDefault(); showPage('dashboard'); };
    } else {
        loginLink.textContent = 'Admin Portal';
        loginLink.onclick = (e) => { e.preventDefault(); showPage('login'); };
    }
}

// ============ MAP & GEO DATA ============
function initMap() {
    // Default center to India
    map = L.map('hospital-map').setView([20.5937, 78.9629], 5);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
        attribution: '&copy; OpenStreetMap contributors & CARTO',
        subdomains: 'abcd',
        maxZoom: 19
    }).addTo(map);
}

async function loadStates() {
    try {
        const res = await fetch(`${API_BASE}/states`);
        statesData = await res.json();

        const stateSelect = document.getElementById('state-select');
        const filterSelect = document.getElementById('hosp-filter-state');

        const optionsHTML = statesData.map(s => `<option value="${s.state_id}">${s.state_name}</option>`).join('');

        stateSelect.innerHTML = `<option value="" disabled selected>Select State</option>` + optionsHTML;
        filterSelect.innerHTML = `<option value="">All States</option>` + optionsHTML;
    } catch (e) {
        console.error("Failed to load states", e);
    }
}

async function onStateChange() {
    const stateId = document.getElementById('state-select').value;
    const districtSelect = document.getElementById('district-select');

    currentSelectedState = statesData.find(s => s.state_id == stateId)?.state_name;

    try {
        const res = await fetch(`${API_BASE}/states/${stateId}/districts`);
        districtsData = await res.json();

        districtSelect.innerHTML = `<option value="" disabled selected>Select District</option>` +
            districtsData.map(d => `<option value="${d.district_id}">${d.district_name}</option>`).join('');

        districtSelect.disabled = false;

        // Auto-zoom to state (approx)
        if (districtsData.length > 0 && districtsData[0].latitude) {
            map.setView([districtsData[0].latitude, districtsData[0].longitude], 7);
        }

    } catch (e) {
        console.error("Failed to load districts", e);
    }
}

async function onDistrictChange() {
    const districtId = document.getElementById('district-select').value;
    const distData = districtsData.find(d => d.district_id == districtId);

    if (distData) {
        currentSelectedDistrict = distData.district_name;

        // Setup Map View
        if (distData.latitude && distData.longitude) {
            map.setView([distData.latitude, distData.longitude], 11);
        }

        // Show hospitals in this district
        fetchAndMapHospitals(distData.district_name);

        setVoiceStatus('Click mic and say "I need a doctor" or a disease', false);
    }
}

function clearMapMarkers() {
    mapMarkers.forEach(m => map.removeLayer(m));
    mapMarkers = [];
}

async function fetchAndMapHospitals(districtName, topHospitalId = null) {
    try {
        const res = await fetch(`${API_BASE}/hospitals?district_name=${encodeURIComponent(districtName)}`);
        const hospitals = await res.json();

        clearMapMarkers();

        hospitals.forEach(h => {
            // Determine marker colors
            let isTop = h.hospital_id === topHospitalId;

            const markerHtmlStyles = `
                background-color: ${isTop ? '#f97316' : '#3b82f6'};
                width: ${isTop ? '2.5rem' : '1.5rem'};
                height: ${isTop ? '2.5rem' : '1.5rem'};
                display: block;
                left: -1.5rem;
                top: -1.5rem;
                position: relative;
                border-radius: 3rem 3rem 0;
                transform: rotate(45deg);
                border: 2px solid #FFFFFF;
                box-shadow: 0 4px 6px rgba(0,0,0,0.3)
            `.trim();

            const customIcon = L.divIcon({
                className: "custom-pin",
                iconAnchor: [0, 24],
                labelAnchor: [-6, 0],
                popupAnchor: [0, -36],
                html: `<span style="${markerHtmlStyles}"></span>`
            });

            const marker = L.marker([h.latitude, h.longitude], { icon: customIcon }).addTo(map);
            marker.bindPopup(`
                <div class="p-1">
                    <h3>🏥 ${h.hospital_name}</h3>
                    <p><strong><span class="rate-badge">⭐ ${h.rating}</span></strong></p>
                    <p style="margin-top: 5px;"><strong>Departments:</strong><br>${h.specializations.split(',').slice(0, 3).join(', ')}</p>
                </div>
            `);

            if (isTop) marker.openPopup();
            mapMarkers.push(marker);
        });

    } catch (e) {
        console.error("Failed to map hospitals", e);
    }
}


// ============ SPEECH RECOGNITION ============
function initSpeechRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
        console.warn('Speech recognition not supported');
        return;
    }

    recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.lang = 'en-IN';

    recognition.onstart = () => {
        isListening = true;
        updateVoiceUI(true);
        setVoiceStatus('Listening... speak now', true);
    };

    recognition.onresult = (event) => {
        let finalTranscript = '';
        let interimTranscript = '';

        for (let i = event.resultIndex; i < event.results.length; i++) {
            if (event.results[i].isFinal) {
                finalTranscript += event.results[i][0].transcript;
            } else {
                interimTranscript += event.results[i][0].transcript;
            }
        }

        if (finalTranscript) {
            showTranscript(finalTranscript);
        } else if (interimTranscript) {
            setVoiceStatus('Hearing: ' + interimTranscript, true);
        }
    };

    recognition.onend = () => {
        isListening = false;
        updateVoiceUI(false);
        if (!document.getElementById('transcript-area').classList.contains('hidden')) {
            setVoiceStatus('Review the text above and click "Find & Auto-Book"', false);
        }
    };

    recognition.onerror = (event) => {
        isListening = false;
        updateVoiceUI(false);
        setVoiceStatus('Error: ' + event.error, false);
    };
}

function toggleVoice() {
    if (!recognition) return showToast('Use Chrome for Voice Features.', 'error');
    if (isListening) {
        recognition.stop();
    } else {
        hideElement('booking-flow-results');
        hideElement('intent-preview');
        hideElement('booking-result');
        recognition.start();
    }
}

function updateVoiceUI(isL) {
    const vis = document.getElementById('voice-visualizer');
    const btn = document.getElementById('mic-button');
    if (isL) {
        vis.classList.add('listening');
        btn.classList.add('listening');
    } else {
        vis.classList.remove('listening');
        btn.classList.remove('listening');
    }
}

function setVoiceStatus(t, active) {
    const el = document.getElementById('voice-status');
    el.textContent = t;
    el.className = 'voice-status' + (active ? ' active' : '');
}

function showTranscript(text) {
    document.getElementById('transcript-area').classList.remove('hidden');
    document.getElementById('transcript-text').textContent = text;
}

function retryVoice() {
    hideElement('transcript-area');
    hideElement('intent-preview');
    hideElement('booking-result');
    setVoiceStatus('Click the mic to speak', false);
}


// ============ BOOKING PIPELINE ============
async function processManualText() {
    const input = document.getElementById('manual-text');
    const text = input.value.trim();
    if (!text) return;
    showTranscript(text);
    await processVoiceText();
    input.value = '';
}

async function processVoiceText() {
    const text = document.getElementById('transcript-text').textContent;
    if (!text) return;

    const btn = document.getElementById('btn-book-now');
    btn.textContent = '⏳ Processing Intent...';
    btn.disabled = true;

    try {
        const payload = {
            text: text,
            patient_name: document.getElementById('patient-name').value || 'Voice User',
            district: currentSelectedDistrict,
            state: currentSelectedState
        };

        const response = await fetch(`${API_BASE}/voice/book`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });

        const data = await response.json();

        document.getElementById('booking-flow-results').classList.remove('hidden');

        if (data.intent) showIntentPreview(data.intent);

        if (data.success && data.matched_hospital) {
            // Re-render map to highlight this specific hospital
            fetchAndMapHospitals(data.matched_hospital.district_name, data.matched_hospital.hospital_id);
            map.setView([data.matched_hospital.latitude, data.matched_hospital.longitude], 14, { animate: true });
        }

        showBookingResult(data);

        if (data.success) {
            speakResponse(data.message);
            showToast('Auto-Booking successful!', 'success');
        } else {
            speakResponse(data.message);
        }

    } catch (error) {
        showBookingResult({ success: false, message: 'Server connection failed.' });
    } finally {
        btn.textContent = '🚀 Find & Auto-Book';
        btn.disabled = false;
        document.getElementById('transcript-area').classList.add('hidden');
    }
}

function showIntentPreview(intent) {
    const container = document.getElementById('intent-preview');
    const grid = document.getElementById('intent-grid');
    container.classList.remove('hidden');

    const items = [
        { label: 'Disease / Symptom', value: intent.disease || '—' },
        { label: 'Specialty Required', value: intent.specialization || '—' },
        { label: 'Map District', value: intent.district || 'Any' },
        { label: 'Specific Hospital', value: intent.hospital_name || 'AI Matched Best' },
    ];

    grid.innerHTML = items.map(item => `
        <div class="intent-chip">
            <span class="intent-chip-label">${item.label}</span>
            <span class="intent-chip-value">${item.value}</span>
        </div>
    `).join('');
}

function showBookingResult(data) {
    const container = document.getElementById('booking-result');
    const content = document.getElementById('result-content');
    container.classList.remove('hidden');

    if (data.success) {
        container.className = 'booking-result success';
        const h = data.matched_hospital;
        const a = data.appointment;

        content.innerHTML = `
            <div style="font-size: 32px; margin-bottom: 10px;">✅</div>
            <h3 style="color: #166534; margin-bottom: 10px;">Booking Confirmed</h3>
            <p style="margin-bottom: 15px;">${data.message}</p>
            <div style="background: white; padding: 15px; border-radius: 8px;">
                <p><strong>Hospital:</strong> ${h.hospital_name}</p>
                <p><strong>Specialty:</strong> ${a.specialization || 'General'}</p>
                <p><strong>District:</strong> ${h.district_name}, ${h.state_name}</p>
                <p><strong>Schedule:</strong> <span class="loc-badge">${a.date} at ${a.time}</span></p>
            </div>
        `;
    } else {
        container.className = 'booking-result error';
        content.innerHTML = `
            <div style="font-size: 32px; margin-bottom: 10px;">⚠️</div>
            <h3 style="color: #991b1b; margin-bottom: 10px;">Booking Failed</h3>
            <p>${data.message}</p>
        `;
    }
}

// ============ TEXT TO SPEECH ============
function speakResponse(text) {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = 'en-IN';
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
}


// ============ ALL HOSPITALS DATABASE ============
async function loadAllHospitals() {
    try {
        let url = `${API_BASE}/hospitals`;

        // Handle external filters if any
        let spec_filter = document.getElementById('hosp-filter-specialty')?.value;
        if (spec_filter) url += `?specialization=${encodeURIComponent(spec_filter)}`;

        // State filter client side logic for simplicity
        let state_filter_id = document.getElementById('hosp-filter-state')?.value;
        let target_state = state_filter_id && statesData ? statesData.find(s => s.state_id == state_filter_id)?.state_name : null;

        const res = await fetch(url);
        let hospitals = await res.json();

        if (target_state) {
            hospitals = hospitals.filter(h => h.state_name === target_state);
        }

        const grid = document.getElementById('hospitals-grid');
        if (!grid) return;

        if (hospitals.length === 0) {
            grid.innerHTML = `<p class="text-center w-100" style="grid-column: 1/-1;">No hospitals found for this filter.</p>`;
            return;
        }

        grid.innerHTML = hospitals.map(h => `
            <div class="hospital-card">
                <div class="mb-3">
                    <span class="hosp-badge rate-badge">⭐ ${h.rating} Rating</span>
                    <span class="hosp-badge loc-badge">📍 ${h.district_name}</span>
                </div>
                <h3 class="mb-2" style="font-size:18px;">${h.hospital_name}</h3>
                <p class="mb-3" style="font-size:13px; color:#64748b;">${h.state_name}</p>
                
                <div style="margin-bottom: 10px;">
                    <strong style="font-size:13px; display:block; margin-bottom:5px;">Top Specialties:</strong>
                    ${h.specializations.split(',').slice(0, 3).map(s =>
            `<span class="hosp-badge spec-badge">${s.trim()}</span>`
        ).join('')}
                </div>
                
                <div style="border-top: 1px solid #e2e8f0; padding-top:10px; margin-top:15px; font-size: 13px;">
                    <div style="display:flex; justify-content:space-between;">
                        <span>Doctors: <strong>${h.available_doctors}+</strong></span>
                        <a href="#" style="color:#4f46e5; text-decoration:none;" onclick="event.preventDefault(); showPage('booking')">Map View →</a>
                    </div>
                </div>
            </div>
        `).join('');
    } catch (err) {
        console.error('Failed to load hospitals:', err);
    }
}


// ============ AUTH / DASHBOARD ============
async function handleLogin(e) {
    e.preventDefault();
    const btn = document.getElementById('login-btn');
    btn.textContent = 'Authenticating...';
    btn.disabled = true;

    try {
        const res = await fetch(`${API_BASE}/auth/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                email: document.getElementById('login-email').value,
                password: document.getElementById('login-password').value
            }),
        });

        if (!res.ok) throw new Error('Login failed');

        const data = await res.json();
        authToken = data.access_token;
        currentUser = data.receptionist;
        localStorage.setItem('smartclinic_token', authToken);

        updateNavForAuth();
        showPage('dashboard');
        showToast('Login Successful', 'success');
    } catch (err) {
        showToast('Login Failed', 'error');
    } finally {
        btn.textContent = 'Access Dashboard';
        btn.disabled = false;
    }
}

async function checkAuth() {
    if (!authToken) return;
    try {
        const res = await fetch(`${API_BASE}/auth/me`, {
            headers: { 'Authorization': `Bearer ${authToken}` },
        });
        if (res.ok) {
            currentUser = await res.json();
            updateNavForAuth();
        } else {
            handleLogout();
        }
    } catch (e) { }
}

function handleLogout() {
    authToken = null;
    currentUser = null;
    localStorage.removeItem('smartclinic_token');
    updateNavForAuth();
    showPage('home');
}

async function loadDashboard() {
    if (!authToken) { showPage('login'); return; }

    try {
        document.getElementById('dash-user-name').textContent = currentUser.name;

        const statsRes = await fetch(`${API_BASE}/stats`);
        const stats = await statsRes.json();
        document.getElementById('stat-hospitals').textContent = stats.total_hospitals;
        document.getElementById('stat-appointments').textContent = stats.total_appointments;
        document.getElementById('stat-confirmed').textContent = stats.confirmed_appointments;
        document.getElementById('stat-cancelled').textContent = stats.cancelled_appointments;

        const apptRes = await fetch(`${API_BASE}/appointments`);
        const appointments = await apptRes.json();

        const tbody = document.getElementById('appointments-tbody');
        const empty = document.getElementById('no-appointments');

        if (appointments.length === 0) {
            tbody.innerHTML = '';
            empty.classList.remove('hidden');
        } else {
            empty.classList.add('hidden');
            tbody.innerHTML = appointments.map(a => `
                <tr>
                    <td>#${a.appointment_id}</td>
                    <td><strong>${a.hospital ? a.hospital.hospital_name : 'N/A'}</strong></td>
                    <td>${a.hospital ? a.hospital.district_name : 'N/A'}</td>
                    <td>${a.patient_name}</td>
                    <td>${a.date} <br> <small>${a.time}</small></td>
                    <td><span class="hosp-badge ${a.status === 'confirmed' ? 'rate-badge' : 'danger-badge'}">${a.status}</span></td>
                    <td>
                        <button class="btn btn-outline borderless p-1" onclick="deleteAppointment(${a.appointment_id})">🗑️</button>
                    </td>
                </tr>
            `).join('');
        }
    } catch (err) {
        console.error('Dashboard error:', err);
    }
}

async function deleteAppointment(id) {
    if (!confirm('Cancel & Delete?')) return;
    try {
        await fetch(`${API_BASE}/appointments/${id}`, {
            method: 'DELETE',
            headers: { 'Authorization': `Bearer ${authToken}` },
        });
        loadDashboard();
        showToast('Deleted', 'info');
    } catch (e) {
        showToast('Error', 'error');
    }
}

// ============ UTILS ============
function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `<span>${type === 'success' ? '✅' : type === 'error' ? '❌' : 'ℹ️'}</span> ${message}`;
    container.appendChild(toast);
    setTimeout(() => { toast.style.opacity = '0'; setTimeout(() => toast.remove(), 300); }, 4000);
}

function hideElement(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('hidden');
}
