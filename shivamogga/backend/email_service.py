"""
SmartClinic GeoVoice Receptionist - Email Confirmation Service
Sends appointment confirmation emails via SMTP.
"""

import smtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
# These would be actual credentials in production
SMTP_USER = os.getenv("SMTP_USER", "test@example.com") 
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "password123")
SMTP_FROM = os.getenv("SMTP_FROM", "reception@smartclinic.geo")


def send_appointment_email(
    to_email: str,
    hospital_name: str,
    specialization: str,
    patient_name: str,
    date: str,
    time: str,
    district: str,
) -> bool:
    """Send appointment confirmation email."""

    if SMTP_USER == "test@example.com" or not SMTP_PASSWORD:
        print("[EMAIL] SMTP not correctly configured. Simulating email send.")
        print(f"[EMAIL] To: {to_email}")
        print(f"[EMAIL] Hospital: {hospital_name}")
        print(f"[EMAIL] Specialization: {specialization}")
        print(f"[EMAIL] Patient: {patient_name}")
        print(f"[EMAIL] Date/Time: {date} at {time} in {district}")
        return True # Simulate success for demo purposes

    subject = "🏥 New Appointment Booked - SmartClinic GeoVoice"

    html_body = f"""
    <div style="font-family: 'Inter', 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #4f46e5 0%, #ec4899 100%); padding: 4px; border-radius: 16px;">
        <div style="background: #ffffff; border-radius: 14px; padding: 40px;">
            <div style="text-align: center; margin-bottom: 30px;">
                <h1 style="color: #4f46e5; margin: 0; font-size: 26px;">🏥 SmartClinic GeoVoice</h1>
                <p style="color: #64748b; font-size: 14px;">Voice Booking Confirmation</p>
            </div>

            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 24px; margin-bottom: 20px;">
                <h2 style="color: #1e293b; margin-top: 0; font-size: 18px; border-bottom: 2px solid #e2e8f0; padding-bottom: 10px;">📋 Booking Details</h2>
                <table style="width: 100%; border-collapse: collapse;">
                    <tr>
                        <td style="padding: 10px 0; color: #64748b; font-weight: 600; width: 40%;">Hospital</td>
                        <td style="padding: 10px 0; color: #0f172a; font-weight: 500;">{hospital_name}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; color: #64748b; font-weight: 600; border-top: 1px solid #f1f5f9;">Specialization</td>
                        <td style="padding: 10px 0; color: #0f172a; border-top: 1px solid #f1f5f9;">{specialization or "General"}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; color: #64748b; font-weight: 600; border-top: 1px solid #f1f5f9;">Patient User</td>
                        <td style="padding: 10px 0; color: #0f172a; border-top: 1px solid #f1f5f9;">{patient_name}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; color: #64748b; font-weight: 600; border-top: 1px solid #f1f5f9;">Date</td>
                        <td style="padding: 10px 0; color: #0f172a; border-top: 1px solid #f1f5f9;">{date}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; color: #64748b; font-weight: 600; border-top: 1px solid #f1f5f9;">Time</td>
                        <td style="padding: 10px 0; color: #0f172a; border-top: 1px solid #f1f5f9;">{time}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; color: #64748b; font-weight: 600; border-top: 1px solid #f1f5f9;">District Location</td>
                        <td style="padding: 10px 0; color: #0f172a; border-top: 1px solid #f1f5f9;">{district}</td>
                    </tr>
                </table>
            </div>

            <p style="color: #94a3b8; font-size: 13px; text-align: center; margin-top: 30px;">
                This appointment was booked via SmartClinic GeoVoice AI Agent. <br>
                Thank you for using our next-generation healthcare platform.
            </p>
        </div>
    </div>
    """

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM or SMTP_USER
        msg["To"] = to_email

        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], to_email, msg.as_string())

        print(f"[EMAIL] Confirmation sent successfully to {to_email}")
        return True

    except Exception as e:
        print(f"[EMAIL] Failed to send email via SMTP: {e}")
        return False
