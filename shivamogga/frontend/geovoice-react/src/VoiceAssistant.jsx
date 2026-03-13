import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';

const VoiceAssistant = ({ hospitalName, onClose }) => {
    const [messages, setMessages] = useState([]);
    const [isListening, setIsListening] = useState(false);
    const recognitionRef = useRef(null);
    const synthesisRef = useRef(window.speechSynthesis);
    const endOfMessagesRef = useRef(null);
    const [isProcessing, setIsProcessing] = useState(false);

    // Initial Greeting
    useEffect(() => {
        const greeting = `Hello! I am the AI assistant for ${hospitalName}. Please tell me about your medical concern, and I will help you right away.`;
        setMessages([{ role: 'ai', text: greeting }]);
        speak(greeting);

        // Setup Speech Recognition
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (SpeechRecognition) {
            recognitionRef.current = new SpeechRecognition();
            recognitionRef.current.lang = 'en-IN';
            recognitionRef.current.continuous = false; // We use push-to-talk style for ultra low latency feel
            recognitionRef.current.interimResults = false;

            recognitionRef.current.onresult = async (event) => {
                const text = event.results[0][0].transcript;
                setIsListening(false);
                handleUserMessage(text);
            };

            recognitionRef.current.onerror = (e) => {
                console.error("Speech Rec Error:", e);
                setIsListening(false);
            };

            recognitionRef.current.onend = () => {
                setIsListening(false);
            };
        }

        return () => {
            if (synthesisRef.current) synthesisRef.current.cancel();
            if (recognitionRef.current) recognitionRef.current.abort();
        };
    }, [hospitalName]);

    // Auto-scroll chat
    useEffect(() => {
        endOfMessagesRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, [messages]);

    const speak = (text) => {
        if (!synthesisRef.current) return;
        synthesisRef.current.cancel(); // Stop any current speech

        const utterance = new SpeechSynthesisUtterance(text);

        // Load voices — must wait for the voiceschanged event on first load
        const setVoiceAndSpeak = () => {
            const voices = synthesisRef.current.getVoices();
            const preferredVoice =
                voices.find(v => v.lang === 'en-GB' && v.name.toLowerCase().includes('female')) ||
                voices.find(v => v.lang === 'en-US' && v.name.toLowerCase().includes('zira')) ||
                voices.find(v => v.lang.startsWith('en'));
            if (preferredVoice) utterance.voice = preferredVoice;
            utterance.rate = 1.6; // Fast, emergency-grade speech
            utterance.pitch = 1.05;
            synthesisRef.current.speak(utterance);
        };

        if (synthesisRef.current.getVoices().length > 0) {
            setVoiceAndSpeak();
        } else {
            synthesisRef.current.addEventListener('voiceschanged', setVoiceAndSpeak, { once: true });
        }
    };

    const handleUserMessage = async (text) => {
        // Add User Message to state AND get the updated messages list for the API
        const updatedMessages = [...messages, { role: 'user', text }];
        setMessages(updatedMessages);
        setIsProcessing(true);

        try {
            // Call backend with full conversation history so responses are contextual
            const resp = await axios.post('http://localhost:8000/api/voice/chat', {
                hospital_name: hospitalName,
                message: text,
                history: updatedMessages  // <-- send full chat history for context
            });

            const reply = resp.data.response;
            setMessages(prev => [...prev, { role: 'ai', text: reply }]);
            speak(reply);
        } catch (error) {
            console.error(error);
            const errorReply = "Connection error. Please try again.";
            setMessages(prev => [...prev, { role: 'ai', text: errorReply }]);
            speak(errorReply);
        } finally {
            setIsProcessing(false);
        }
    };

    const toggleListen = () => {
        if (!recognitionRef.current) return alert("Your browser doesn't support the Speech API");

        if (isListening) {
            recognitionRef.current.stop();
        } else {
            // If AI is speaking, interrupt it when user clicks mic
            if (synthesisRef.current.speaking) {
                synthesisRef.current.cancel();
            }
            setIsListening(true);
            recognitionRef.current.start();
        }
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-70 backdrop-blur-sm px-4">
            <div className="w-full max-w-md bg-[#050b14] border-2 border-[#00f3ff] rounded-2xl shadow-[0_0_30px_rgba(0,243,255,0.3)] flex flex-col overflow-hidden relative">

                {/* Header */}
                <div className="bg-[#00f3ff] bg-opacity-10 p-4 border-b border-[#00f3ff] flex justify-between items-center">
                    <div>
                        <h2 className="text-[#00f3ff] font-bold tracking-widest text-lg uppercase">AI ASSISTANT</h2>
                        <p className="text-[10px] text-[#b026ff] uppercase tracking-wider">{hospitalName} LINK ACTIVE</p>
                    </div>
                    <button
                        onClick={onClose}
                        className="text-[#ff2a2a] hover:text-white text-2xl font-bold leading-none"
                    >
                        &times;
                    </button>
                </div>

                {/* Chat Log */}
                <div className="flex-1 p-4 h-80 overflow-y-auto space-y-4 cyberpunk-scroll">
                    {messages.map((msg, i) => (
                        <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                            <div className={`max-w-[80%] rounded-lg p-3 text-sm shadow-md ${msg.role === 'user'
                                ? 'bg-[rgba(176,38,255,0.2)] border border-[#b026ff] text-white rounded-br-none'
                                : 'bg-[rgba(0,243,255,0.1)] border border-[#00f3ff] text-[#e0ffff] rounded-bl-none'
                                }`}>
                                {msg.role === 'ai' && <strong className="block text-xs text-[#00f3ff] mb-1">AI SYS:</strong>}
                                {msg.text}
                            </div>
                        </div>
                    ))}
                    {isProcessing && (
                        <div className="flex justify-start">
                            <div className="bg-[rgba(0,243,255,0.1)] border border-[#00f3ff] text-[#00f3ff] rounded-bl-none max-w-[80%] rounded-lg p-3 text-sm italic animate-pulse">
                                processing audio telemetry...
                            </div>
                        </div>
                    )}
                    <div ref={endOfMessagesRef} />
                </div>

                {/* Voice Controls */}
                <div className="p-6 bg-black flex flex-col items-center justify-center border-t border-[rgba(0,243,255,0.3)]">

                    {/* Pulsing visualizer (CSS pure) */}
                    <div className="mb-6 h-8 flex items-center justify-center space-x-1">
                        {isListening || isProcessing ? (
                            <>
                                <span className="block w-1 rounded bg-[#00f3ff] h-4 animate-[bounce_1s_infinite_0ms]"></span>
                                <span className="block w-1 rounded bg-[#b026ff] h-8 animate-[bounce_1s_infinite_100ms]"></span>
                                <span className="block w-1 rounded bg-[#00f3ff] h-6 animate-[bounce_1s_infinite_200ms]"></span>
                                <span className="block w-1 rounded bg-[#b026ff] h-8 animate-[bounce_1s_infinite_300ms]"></span>
                                <span className="block w-1 rounded bg-[#00f3ff] h-4 animate-[bounce_1s_infinite_400ms]"></span>
                            </>
                        ) : (
                            <span className="text-[#00f3ff] text-xs font-mono opacity-50 tracking-widest">SYSTEM IDLE</span>
                        )}
                    </div>

                    <button
                        onClick={toggleListen}
                        className={`w-20 h-20 rounded-full flex items-center justify-center text-3xl transition-all duration-300 ${isListening
                            ? 'bg-[#b026ff] text-white shadow-[0_0_30px_rgba(176,38,255,0.8)] scale-110'
                            : 'bg-transparent border-2 border-[#00f3ff] text-[#00f3ff] hover:bg-[rgba(0,243,255,0.2)] shadow-[0_0_15px_rgba(0,243,255,0.5)]'
                            }`}
                    >
                        🎙️
                    </button>
                    {isListening && <p className="text-xs text-[#b026ff] mt-4 tracking-widest animate-pulse font-bold">LISTENING...</p>}
                    {!isListening && <p className="text-xs text-gray-500 mt-4 tracking-widest uppercase">Tap to Speak</p>}
                </div>
            </div>
        </div>
    );
};

export default VoiceAssistant;
