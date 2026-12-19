import os
import io
import html
import hmac
import hashlib
import secrets
import traceback
import base64
import json
import socket
import urllib.request
import urllib.error

from datetime import datetime

import mysql.connector
from mysql.connector import IntegrityError

import qrcode

from fastapi import (
    FastAPI,
    HTTPException,
    BackgroundTasks,
    Header as FastAPIHeader
)

from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, HTMLResponse
from pydantic import BaseModel, EmailStr

from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import landscape, A6
from reportlab.lib.utils import ImageReader, simpleSplit

from database import get_connection


# =========================================================
# APPLICATION CONFIGURATION
# =========================================================

app = FastAPI(title="CampusConnect Event Registration API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

BACKGROUND_IMAGE = os.path.join(
    BASE_DIR,
    "frontend",
    "festival-bg.png"
)

PUBLIC_BASE_URL = os.getenv(
    "PUBLIC_BASE_URL",
    "http://127.0.0.1:8000"
).rstrip("/")


# =========================================================
# RESEND EMAIL CONFIGURATION
# =========================================================

RESEND_API_URL = "https://api.resend.com/emails"

RESEND_FROM_EMAIL = os.getenv(
    "RESEND_FROM_EMAIL",
    "CampusConnect <onboarding@resend.dev>"
)


def send_resend_email(
    to_email,
    subject,
    html_body,
    text_body,
    attachments=None
):
    api_key = os.getenv("RESEND_API_KEY")

    if not api_key:
        raise RuntimeError(
            "RESEND_API_KEY is not configured."
        )

    print("\n========== RESEND NETWORK DIAGNOSTICS ==========")
    print("RESEND API HOST: api.resend.com")
    print("API KEY CONFIGURED:", bool(api_key))

    # Diagnostic only: report DNS and IPv4/IPv6 connectivity.
    # A failed diagnostic must not prevent the actual HTTPS request,
    # because urllib may use a different address-selection strategy.
    try:
        addresses = socket.getaddrinfo(
            "api.resend.com",
            443,
            family=socket.AF_UNSPEC,
            type=socket.SOCK_STREAM
        )

        unique_addresses = []
        seen_addresses = set()

        for family, socktype, proto, canonname, sockaddr in addresses:
            address = sockaddr[0]
            key = (family, address)

            if key not in seen_addresses:
                seen_addresses.add(key)
                unique_addresses.append(
                    (family, socktype, proto, sockaddr)
                )

        print("DNS RESOLUTION: SUCCESS")
        print(
            "RESOLVED ADDRESSES:",
            ", ".join(
                address[1][0]
                for address in unique_addresses
            ) or "None"
        )

        for family, socktype, proto, sockaddr in unique_addresses:
            protocol = (
                "IPv4" if family == socket.AF_INET
                else "IPv6" if family == socket.AF_INET6
                else f"Address family {family}"
            )

            diagnostic_socket = None

            try:
                diagnostic_socket = socket.socket(
                    family,
                    socktype,
                    proto
                )
                diagnostic_socket.settimeout(8)
                diagnostic_socket.connect(sockaddr)

                print(f"{protocol} TCP CONNECTION: SUCCESS")

            except OSError as diagnostic_error:
                print(
                    f"{protocol} TCP CONNECTION FAILED:",
                    type(diagnostic_error).__name__,
                    str(diagnostic_error)
                )

            finally:
                if diagnostic_socket is not None:
                    diagnostic_socket.close()

    except Exception as diagnostic_error:
        print(
            "NETWORK DIAGNOSTIC COULD NOT COMPLETE:",
            type(diagnostic_error).__name__,
            str(diagnostic_error)
        )

    print("========== END NETWORK DIAGNOSTICS ==========\n")

    payload = {
        "from": RESEND_FROM_EMAIL,
        "to": [str(to_email)],
        "subject": subject,
        "html": html_body,
        "text": text_body
    }

    if attachments:
        payload["attachments"] = attachments

    data = json.dumps(payload).encode("utf-8")

    email_request = urllib.request.Request(
        RESEND_API_URL,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        print("ATTEMPTING RESEND HTTPS REQUEST...")

        with urllib.request.urlopen(
            email_request,
            timeout=30
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

            print(
                "RESEND EMAIL ACCEPTED:",
                result.get("id")
            )

            return result

    except urllib.error.HTTPError as error:
        error_body = error.read().decode(
            "utf-8",
            errors="replace"
        )

        print(
            "RESEND API ERROR:",
            error.code,
            error_body
        )

        raise

    except urllib.error.URLError as error:
        print(
            "RESEND CONNECTION ERROR:",
            repr(error.reason)
        )
        traceback.print_exc()
        raise

    except OSError as error:
        print(
            "RESEND NETWORK ERROR:",
            type(error).__name__,
            str(error)
        )
        traceback.print_exc()
        raise


# =========================================================
# REQUEST MODELS
# =========================================================

class Registration(BaseModel):
    student_name: str
    roll_no: str
    department: str
    year: int
    email: EmailStr
    phone: str
    event_name: str


class QRVerificationRequest(BaseModel):
    token: str


class TicketOTPRequest(BaseModel):
    email: EmailStr


class TicketOTPVerifyRequest(BaseModel):
    email: EmailStr
    otp: str


# =========================================================
# QR TOKEN GENERATOR
# =========================================================

def create_qr_token():
    return secrets.token_urlsafe(32)


# =========================================================
# SECURE TICKET OTP CONFIGURATION
# =========================================================

OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60
TICKET_ACCESS_MINUTES = 10


def hash_ticket_secret(value, email):

    secret = os.getenv("TICKET_OTP_SECRET")

    if not secret:
        raise HTTPException(
            status_code=503,
            detail="Ticket security is not configured."
        )

    raw = f"{email}:{value}".encode("utf-8")

    return hmac.new(
        secret.encode("utf-8"),
        raw,
        hashlib.sha256
    ).hexdigest()


def ensure_ticket_security_table(cursor):

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ticket_access_otps (

            email VARCHAR(254) PRIMARY KEY,

            otp_hash CHAR(64) NULL,

            expires_at DATETIME NULL,

            attempts INT NOT NULL DEFAULT 0,

            resend_after DATETIME NULL,

            access_token_hash CHAR(64) NULL,

            access_expires_at DATETIME NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP

        ) ENGINE=InnoDB
    """)


# =========================================================
# SEND TICKET OTP EMAIL
# =========================================================

def send_ticket_otp_email(email, otp):

    subject = (
        "CampusConnect | Your Ticket Verification Code"
    )

    text_body = f"""
Hello!

You requested secure access to your CampusConnect event ticket.

Your verification code is:

{otp}

This code expires in 5 minutes.

Do not share this code with anyone.

If you did not request this code, you can ignore this email.

CampusConnect Team
ONE CAMPUS. ENDLESS ENERGY.
"""

    html_body = f"""
<!DOCTYPE html>
<html>
<body style="
    margin:0;
    padding:30px;
    background:#080D25;
    font-family:Arial,sans-serif;
">

<div style="
    max-width:480px;
    margin:auto;
    padding:30px;
    background:#151536;
    border:1px solid #7C3AED;
    border-radius:16px;
    text-align:center;
">

    <h1 style="color:#A78BFA;">
        CAMPUSCONNECT
    </h1>

    <h2 style="color:white;">
        Verify Your Email
    </h2>

    <p style="color:#CBD5E1;">
        Use this code to access your event ticket.
    </p>

    <div style="
        padding:20px;
        margin:25px 0;
        background:#0C1028;
        border:1px dashed #22D3EE;
        border-radius:10px;
    ">

        <h1 style="
            color:#67E8F9;
            letter-spacing:8px;
        ">
            {otp}
        </h1>

    </div>

    <p style="color:#CBD5E1;">
        This code expires in 5 minutes.
    </p>

    <p style="color:#94A3B8;font-size:12px;">
        Never share your verification code.
    </p>

    <p style="color:#A78BFA;">
        ONE CAMPUS. ENDLESS ENERGY.
    </p>

</div>

</body>
</html>
"""

    return send_resend_email(
        to_email=email,
        subject=subject,
        html_body=html_body,
        text_body=text_body
    )


# =========================================================
# REQUEST TICKET OTP
# =========================================================

@app.post("/ticket/request-otp")
def request_ticket_otp(request: TicketOTPRequest):

    email = str(request.email).strip().lower()

    connection = None
    cursor = None

    otp = None

    generic_message = (
        "If a registration matches this email, "
        "a verification code will be sent."
    )

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        ensure_ticket_security_table(cursor)

        connection.commit()

        cursor.execute(
            """
            SELECT id
            FROM event_registrations
            WHERE LOWER(email) = %s
            LIMIT 1
            """,
            (email,)
        )

        registration = cursor.fetchone()

        if not registration:
            return {"message": generic_message}

        cursor.execute(
            """
            SELECT
                resend_after,
                resend_after > NOW() AS cooldown_active
            FROM ticket_access_otps
            WHERE email = %s
            """,
            (email,)
        )

        existing = cursor.fetchone()

        if existing and existing["cooldown_active"]:
            return {"message": generic_message}

        otp = f"{secrets.randbelow(1000000):06d}"

        otp_hash = hash_ticket_secret(
            otp,
            email
        )

        cursor.execute(
            """
            INSERT INTO ticket_access_otps
            (
                email,
                otp_hash,
                expires_at,
                attempts,
                resend_after,
                access_token_hash,
                access_expires_at
            )
            VALUES
            (
                %s,
                %s,
                DATE_ADD(NOW(), INTERVAL 5 MINUTE),
                0,
                DATE_ADD(NOW(), INTERVAL 60 SECOND),
                NULL,
                NULL
            )
            ON DUPLICATE KEY UPDATE

                otp_hash = VALUES(otp_hash),

                expires_at = VALUES(expires_at),

                attempts = 0,

                resend_after = VALUES(resend_after),

                access_token_hash = NULL,

                access_expires_at = NULL
            """,
            (email, otp_hash)
        )

        connection.commit()

    except HTTPException:
        raise

    except Exception as error:

        if connection:
            connection.rollback()

        print("OTP REQUEST ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Could not process ticket access request."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    try:

        send_ticket_otp_email(email, otp)

        print("TICKET OTP SENT:", email)

    except Exception as error:

        print("OTP EMAIL DELIVERY ERROR:", str(error))
        traceback.print_exc()

        connection = None
        cursor = None

        try:

            connection = get_connection()
            cursor = connection.cursor()

            cursor.execute(
                """
                UPDATE ticket_access_otps
                SET
                    otp_hash = NULL,
                    expires_at = NULL
                WHERE email = %s
                """,
                (email,)
            )

            connection.commit()

        except Exception as cleanup_error:

            print(
                "OTP CLEANUP ERROR:",
                str(cleanup_error)
            )

        finally:

            if cursor:
                cursor.close()

            if connection and connection.is_connected():
                connection.close()

        raise HTTPException(
            status_code=503,
            detail=(
                "Verification email could not be delivered. "
                "Please try again later."
            )
        )

    return {"message": generic_message}


# =========================================================
# VERIFY TICKET OTP
# =========================================================

@app.post("/ticket/verify-otp")
def verify_ticket_otp(request: TicketOTPVerifyRequest):

    email = str(request.email).strip().lower()
    otp = request.otp.strip()

    if not otp.isdigit() or len(otp) != 6:

        raise HTTPException(
            status_code=400,
            detail="Enter a valid six-digit OTP."
        )

    connection = None
    cursor = None

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        ensure_ticket_security_table(cursor)

        connection.commit()

        cursor.execute(
            """
            SELECT
                otp_hash,
                expires_at,
                attempts
            FROM ticket_access_otps
            WHERE email = %s
            FOR UPDATE
            """,
            (email,)
        )

        record = cursor.fetchone()

        if not record or not record["otp_hash"]:

            raise HTTPException(
                status_code=400,
                detail="Invalid or expired verification code."
            )

        cursor.execute(
            """
            SELECT expires_at > NOW() AS is_valid
            FROM ticket_access_otps
            WHERE email = %s
            """,
            (email,)
        )

        expiry = cursor.fetchone()

        if not expiry or not expiry["is_valid"]:

            raise HTTPException(
                status_code=400,
                detail="Verification code has expired."
            )

        if record["attempts"] >= OTP_MAX_ATTEMPTS:

            raise HTTPException(
                status_code=429,
                detail=(
                    "Too many incorrect attempts. "
                    "Request a new verification code."
                )
            )

        supplied_hash = hash_ticket_secret(
            otp,
            email
        )

        if not hmac.compare_digest(
            supplied_hash,
            record["otp_hash"]
        ):

            cursor.execute(
                """
                UPDATE ticket_access_otps
                SET
                    attempts = attempts + 1,
                    expires_at = CASE
                        WHEN attempts + 1 >= %s
                        THEN NOW()
                        ELSE expires_at
                    END
                WHERE email = %s
                """,
                (OTP_MAX_ATTEMPTS, email)
            )

            connection.commit()

            raise HTTPException(
                status_code=400,
                detail="Incorrect verification code."
            )

        access_token = secrets.token_urlsafe(32)

        access_hash = hashlib.sha256(
            access_token.encode("utf-8")
        ).hexdigest()

        cursor.execute(
            """
            UPDATE ticket_access_otps
            SET
                otp_hash = NULL,
                expires_at = NULL,
                access_token_hash = %s,
                access_expires_at =
                    DATE_ADD(NOW(), INTERVAL 10 MINUTE)
            WHERE email = %s
            """,
            (access_hash, email)
        )

        connection.commit()

        return {
            "message": "Email verified successfully.",
            "access_token": access_token,
            "expires_in": TICKET_ACCESS_MINUTES * 60
        }

    except HTTPException:

        if connection:
            connection.rollback()

        raise

    except Exception as error:

        if connection:
            connection.rollback()

        print("OTP VERIFICATION ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Could not verify your code."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# =========================================================
# SECURE TICKET DOWNLOAD
# =========================================================

@app.get("/ticket/secure-download/{access_token}")
def secure_ticket_download(access_token: str):

    if len(access_token) > 200:

        raise HTTPException(
            status_code=401,
            detail="Invalid or expired ticket access."
        )

    connection = None
    cursor = None

    access_hash = hashlib.sha256(
        access_token.encode("utf-8")
    ).hexdigest()

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT email
            FROM ticket_access_otps
            WHERE
                access_token_hash = %s
                AND access_expires_at > NOW()
            FOR UPDATE
            """,
            (access_hash,)
        )

        access = cursor.fetchone()

        if not access:

            raise HTTPException(
                status_code=401,
                detail=(
                    "Invalid or expired ticket access. "
                    "Verify your email again."
                )
            )

        email = access["email"]

        cursor.execute(
            """
            UPDATE ticket_access_otps
            SET
                access_token_hash = NULL,
                access_expires_at = NULL
            WHERE email = %s
            """,
            (email,)
        )

        connection.commit()

    except HTTPException:

        if connection:
            connection.rollback()

        raise

    except Exception as error:

        if connection:
            connection.rollback()

        print("SECURE DOWNLOAD ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Could not authorize ticket download."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    connection = None
    cursor = None

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT id
            FROM event_registrations
            WHERE LOWER(email) = %s
            ORDER BY registered_at DESC, id DESC
            LIMIT 1
            """,
            (email,)
        )

        registration = cursor.fetchone()

        if not registration:

            raise HTTPException(
                status_code=404,
                detail="No ticket found."
            )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    registration_data = get_registration(
        registration["id"]
    )

    ticket_pdf = generate_ticket(
        registration_data,
        registration["id"]
    )

    return StreamingResponse(
        io.BytesIO(ticket_pdf),
        media_type="application/pdf",
        headers={
            "Content-Disposition":
                'attachment; filename="CampusConnect_Secure_Ticket.pdf"',
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache"
        }
    )


# =========================================================
# QR CODE GENERATOR
# =========================================================

def generate_qr_image(token):

    verification_url = (
        f"{PUBLIC_BASE_URL}/verify?token={token}"
    )

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=12,
        border=4
    )

    qr.add_data(verification_url)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color="#111827",
        back_color="#FFFFFF"
    ).convert("RGB")

    buffer = io.BytesIO()

    image.save(
        buffer,
        format="PNG"
    )

    buffer.seek(0)

    return buffer


# =========================================================
# PREMIUM PDF TICKET GENERATOR
# =========================================================

def generate_ticket(student, registration_id):

    buffer = io.BytesIO()

    width, height = landscape(A6)

    pdf = canvas.Canvas(
        buffer,
        pagesize=(width, height)
    )

    pdf.setFillColor(HexColor("#FFFFFF"))

    pdf.rect(
        0, 0,
        width, height,
        fill=1,
        stroke=0
    )

    pdf.setStrokeColor(HexColor("#CBD5E1"))
    pdf.setLineWidth(1)

    pdf.roundRect(
        12, 12,
        width - 24,
        height - 24,
        12,
        fill=0,
        stroke=1
    )

    pdf.setFillColor(HexColor("#6D28D9"))

    pdf.roundRect(
        12,
        height - 19,
        width - 24,
        7,
        4,
        fill=1,
        stroke=0
    )

    NAVY = HexColor("#172554")
    PURPLE = HexColor("#6D28D9")
    CYAN = HexColor("#0891B2")
    MUTED = HexColor("#64748B")
    DARK = HexColor("#0F172A")
    LIGHT = HexColor("#F1F5F9")
    GREEN = HexColor("#15803D")

    def draw_text(
        x, y, value,
        size=9,
        color=DARK,
        font="Helvetica"
    ):

        pdf.setFont(font, size)
        pdf.setFillColor(color)
        pdf.drawString(x, y, str(value))

    def draw_centered(
        x, y, value,
        size=9,
        color=DARK,
        font="Helvetica"
    ):

        pdf.setFont(font, size)
        pdf.setFillColor(color)
        pdf.drawCentredString(x, y, str(value))

    def draw_field(
        x, y, label, value,
        max_width=115
    ):

        draw_text(
            x, y,
            label.upper(),
            6.5,
            MUTED,
            "Helvetica-Bold"
        )

        lines = simpleSplit(
            str(value),
            "Helvetica-Bold",
            8.5,
            max_width
        )

        for index, line in enumerate(lines[:2]):

            draw_text(
                x,
                y - 13 - (index * 10),
                line,
                8.5,
                NAVY,
                "Helvetica-Bold"
            )

    draw_text(
        28,
        height - 45,
        "CAMPUSCONNECT",
        18,
        PURPLE,
        "Helvetica-Bold"
    )

    draw_text(
        29,
        height - 59,
        "OFFICIAL EVENT ACCESS PASS",
        7,
        MUTED,
        "Helvetica-Bold"
    )

    pdf.setFillColor(HexColor("#DCFCE7"))

    pdf.roundRect(
        28,
        height - 87,
        137,
        17,
        7,
        fill=1,
        stroke=0
    )

    draw_text(
        37,
        height - 81,
        "REGISTRATION CONFIRMED",
        7,
        GREEN,
        "Helvetica-Bold"
    )

    event_lines = simpleSplit(
        str(student["event_name"]),
        "Helvetica-Bold",
        13,
        245
    )

    event_y = height - 111

    for line in event_lines[:2]:

        draw_text(
            28,
            event_y,
            line,
            13,
            NAVY,
            "Helvetica-Bold"
        )

        event_y -= 16

    panel_x = 25
    panel_y = 61
    panel_width = 255
    panel_height = 103

    pdf.setFillColor(LIGHT)

    pdf.roundRect(
        panel_x,
        panel_y,
        panel_width,
        panel_height,
        9,
        fill=1,
        stroke=0
    )

    draw_field(
        37, 145,
        "Attendee Name",
        student["student_name"],
        225
    )

    draw_field(
        37, 108,
        "Roll Number",
        student["roll_no"],
        105
    )

    draw_field(
        158, 108,
        "Department",
        student["department"],
        110
    )

    draw_field(
        37, 76,
        "Academic Year",
        f"Year {student['year']}",
        105
    )

    draw_field(
        158, 76,
        "Registration ID",
        f"CC-{registration_id:06d}",
        110
    )

    qr_image = generate_qr_image(
        student["qr_token"]
    )

    qr_x = 310
    qr_y = 110
    qr_size = 82

    pdf.setFillColor(HexColor("#F8FAFC"))
    pdf.setStrokeColor(HexColor("#E2E8F0"))
    pdf.setLineWidth(0.8)

    pdf.roundRect(
        298,
        67,
        110,
        165,
        10,
        fill=1,
        stroke=1
    )

    draw_centered(
        qr_x + qr_size / 2,
        213,
        "YOUR ENTRY PASS",
        7,
        PURPLE,
        "Helvetica-Bold"
    )

    pdf.setFillColor(white)

    pdf.roundRect(
        qr_x - 4,
        qr_y - 4,
        qr_size + 8,
        qr_size + 8,
        5,
        fill=1,
        stroke=0
    )

    pdf.drawImage(
        ImageReader(qr_image),
        qr_x,
        qr_y,
        width=qr_size,
        height=qr_size,
        preserveAspectRatio=True,
        mask="auto"
    )

    draw_centered(
        qr_x + qr_size / 2,
        96,
        "SCAN TO VERIFY",
        7,
        NAVY,
        "Helvetica-Bold"
    )

    draw_centered(
        qr_x + qr_size / 2,
        84,
        "Keep this ticket safe",
        6,
        MUTED
    )

    pdf.setStrokeColor(HexColor("#E2E8F0"))
    pdf.setLineWidth(0.7)

    pdf.line(
        27, 44,
        width - 27, 44
    )

    draw_text(
        28, 29,
        "ONE CAMPUS. ENDLESS ENERGY.",
        7,
        PURPLE,
        "Helvetica-Bold"
    )

    draw_text(
        width - 125,
        29,
        "CAMPUSCONNECT 2026",
        6.5,
        MUTED,
        "Helvetica-Bold"
    )

    pdf.save()

    buffer.seek(0)

    return buffer.getvalue()


# =========================================================
# PUBLIC QR VERIFICATION
# =========================================================

@app.get("/verify", response_class=HTMLResponse)
def public_verify_ticket(token: str):

    if not token or len(token) > 200:

        raise HTTPException(
            status_code=400,
            detail="Invalid verification request."
        )

    connection = None
    cursor = None

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                id,
                checked_in_at
            FROM event_registrations
            WHERE qr_token = %s
            """,
            (token,)
        )

        registration = cursor.fetchone()

        if not registration:

            return HTMLResponse(
                """
                <!DOCTYPE html>
                <html>
                <body style="
                    font-family:Arial;
                    text-align:center;
                    padding:60px;
                    background:#f8fafc;
                ">
                    <h1 style="color:#dc2626;">
                        Invalid Ticket
                    </h1>
                    <p>
                        This CampusConnect ticket could not be verified.
                    </p>
                </body>
                </html>
                """,
                status_code=404
            )

        already_checked_in = (
            registration["checked_in_at"] is not None
        )

        status = (
            "ALREADY CHECKED IN"
            if already_checked_in
            else "VALID REGISTRATION"
        )

        status_color = (
            "#d97706"
            if already_checked_in
            else "#15803d"
        )

        return HTMLResponse(
            f"""
            <!DOCTYPE html>
            <html>

            <head>
                <meta name="viewport"
                content="width=device-width, initial-scale=1">

                <title>CampusConnect Verification</title>
            </head>

            <body style="
                margin:0;
                min-height:100vh;
                display:flex;
                align-items:center;
                justify-content:center;
                background:#f1f5f9;
                font-family:Arial,sans-serif;
                padding:20px;
                box-sizing:border-box;
            ">

                <div style="
                    width:100%;
                    max-width:420px;
                    background:white;
                    padding:30px;
                    border-radius:18px;
                    box-shadow:0 10px 35px #00000012;
                    text-align:center;
                ">

                    <h1 style="color:#6d28d9;">
                        CAMPUSCONNECT
                    </h1>

                    <div style="
                        display:inline-block;
                        padding:12px 20px;
                        border-radius:25px;
                        background:{status_color}18;
                        color:{status_color};
                        font-weight:bold;
                    ">
                        {status}
                    </div>

                    <h2 style="color:#172554;">
                        Ticket Verified
                    </h2>

                    <p style="color:#64748b;">
                        This ticket has been successfully checked
                        by the CampusConnect verification service.
                    </p>

                    <p style="
                        color:#64748b;
                        font-size:13px;
                    ">
                        Personal registration information is
                        available only to authorized organizers.
                    </p>

                    <p style="
                        color:#6d28d9;
                        font-weight:bold;
                    ">
                        ONE CAMPUS. ENDLESS ENERGY.
                    </p>

                </div>

            </body>
            </html>
            """
        )

    except mysql.connector.Error as error:

        print("PUBLIC VERIFICATION ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Verification service unavailable."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# =========================================================
# EMAIL CONFIRMATION SENDER - RESEND
# =========================================================

def send_confirmation_email(
    student,
    registration_id,
    ticket_pdf
):

    name = html.escape(str(student["student_name"]))
    event = html.escape(str(student["event_name"]))
    roll = html.escape(str(student["roll_no"]))
    department = html.escape(str(student["department"]))
    year = html.escape(str(student["year"]))

    registration_code = f"CC-{registration_id:06d}"

    subject = "You're Registered! | CampusConnect"

    plain_text = f"""
Hello {student['student_name']}!

Your CampusConnect registration is confirmed!

Event: {student['event_name']}
Name: {student['student_name']}
Roll Number: {student['roll_no']}
Department: {student['department']}
Academic Year: {student['year']}

Registration ID: {registration_code}

Your personalized PDF ticket is attached.

Please keep your ticket safe and bring it to the event.

ONE CAMPUS. ENDLESS ENERGY.

CampusConnect Team
"""

    html_body = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
</head>

<body style="
    margin:0;
    padding:20px 8px;
    background:#080D25;
    font-family:Arial,Helvetica,sans-serif;
">

<table width="100%" cellpadding="0" cellspacing="0"
style="max-width:620px;margin:auto;">

<tr>
<td style="
    background:#151536;
    border:1px solid #7C3AED;
    border-radius:16px;
">

<table width="100%" cellpadding="0" cellspacing="0"
style="background:#21134D;">

<tr>
<td style="padding:35px 20px;text-align:center;">

<p style="
    color:#67E8F9;
    font-size:13px;
    font-weight:bold;
    letter-spacing:3px;
">
CAMPUSCONNECT 2026
</p>

<h1 style="color:#FFFFFF;font-size:34px;">
YOU'RE IN!
</h1>

<p style="color:#C4B5FD;font-size:16px;">
Your registration is officially confirmed!
</p>

<p style="
    display:inline-block;
    padding:10px 20px;
    border:1px solid #22D3EE;
    border-radius:25px;
    color:#67E8F9;
    font-size:12px;
    font-weight:bold;
">
REGISTRATION SUCCESSFUL
</p>

</td>
</tr>
</table>

<table width="100%" cellpadding="0" cellspacing="0">
<tr>
<td style="padding:25px 28px;">

<h2 style="color:#FFFFFF;">
Hey {name}!
</h2>

<p style="
    color:#CBD5E1;
    font-size:15px;
    line-height:1.8;
">
Your place at the event is confirmed.
Get ready for an unforgettable campus experience!
</p>

</td>
</tr>
</table>

<table width="90%" align="center"
cellpadding="0" cellspacing="0"
style="
    background:#202044;
    border:1px solid #7C3AED;
    border-radius:13px;
">

<tr>
<td style="padding:22px;">

<h2 style="color:#A78BFA;font-size:17px;">
YOUR REGISTRATION DETAILS
</h2>

<p style="color:#94A3B8;font-size:11px;">
EVENT
</p>

<p style="
    color:#FFFFFF;
    font-size:21px;
    font-weight:bold;
">
{event}
</p>

<hr style="border:0;border-top:1px solid #41416A;">

<table width="100%" cellpadding="8" cellspacing="0">

<tr>
<td style="color:#94A3B8;font-size:13px;">Student</td>
<td align="right" style="color:#FFFFFF;font-size:13px;">{name}</td>
</tr>

<tr>
<td style="color:#94A3B8;font-size:13px;">Roll Number</td>
<td align="right" style="color:#FFFFFF;font-size:13px;">{roll}</td>
</tr>

<tr>
<td style="color:#94A3B8;font-size:13px;">Department</td>
<td align="right" style="color:#FFFFFF;font-size:13px;">{department}</td>
</tr>

<tr>
<td style="color:#94A3B8;font-size:13px;">Academic Year</td>
<td align="right" style="color:#FFFFFF;font-size:13px;">Year {year}</td>
</tr>

</table>

<div style="
    margin-top:18px;
    padding:15px;
    text-align:center;
    background:#11152F;
    border:1px dashed #22D3EE;
    border-radius:9px;
">

<p style="color:#94A3B8;font-size:11px;">
REGISTRATION ID
</p>

<p style="
    color:#67E8F9;
    font-size:23px;
    font-weight:bold;
    letter-spacing:2px;
">
{registration_code}
</p>

</div>

</td>
</tr>
</table>

<table width="90%" align="center"
cellpadding="0" cellspacing="0"
style="
    margin-top:20px;
    background:#182B42;
    border:1px solid #0891B2;
    border-radius:13px;
">

<tr>
<td style="padding:24px;text-align:center;">

<p style="font-size:35px;">&#127915;</p>

<h2 style="color:#67E8F9;">
YOUR EVENT PASS IS READY!
</h2>

<p style="
    color:#CBD5E1;
    font-size:14px;
    line-height:1.7;
">
Your personalized ticket is attached to this email as a PDF.
It includes your unique QR verification code.
</p>

<p style="
    display:inline-block;
    padding:13px 20px;
    background:#6D28D9;
    border-radius:8px;
    color:#FFFFFF;
    font-weight:bold;
">
DOWNLOAD YOUR PDF ATTACHMENT
</p>

</td>
</tr>
</table>

<table width="100%" cellpadding="0" cellspacing="0">
<tr>
<td style="padding:25px 28px;">

<h2 style="color:#C4B5FD;">
WHAT'S NEXT?
</h2>

<p style="
    color:#CBD5E1;
    font-size:14px;
    line-height:2;
">
Keep this confirmation email safe.<br>
Download your attached event ticket.<br>
Bring your ticket to the event.<br>
Get ready for the excitement!
</p>

</td>
</tr>
</table>

<table width="100%" cellpadding="0" cellspacing="0"
style="background:#0C1028;">

<tr>
<td style="
    padding:27px 20px;
    text-align:center;
    border-top:1px solid #41416A;
">

<h2 style="color:#A78BFA;letter-spacing:2px;">
CAMPUSCONNECT
</h2>

<p style="
    color:#67E8F9;
    font-size:12px;
    font-weight:bold;
">
ONE CAMPUS. ENDLESS ENERGY.
</p>

<p style="color:#64748B;font-size:11px;">
Automated registration confirmation email.
</p>

<p style="color:#64748B;font-size:11px;">
© 2026 CampusConnect
</p>

</td>
</tr>
</table>

</td>
</tr>
</table>

</body>
</html>
"""

    attachment = {
        "filename": (
            f"CampusConnect_Ticket_{registration_id}.pdf"
        ),
        "content": base64.b64encode(
            ticket_pdf
        ).decode("ascii")
    }

    try:

        send_resend_email(
            to_email=student["email"],
            subject=subject,
            html_body=html_body,
            text_body=plain_text,
            attachments=[attachment]
        )

        print(
            "EMAIL SENT SUCCESSFULLY:",
            student["email"]
        )

    except Exception as error:

        print("\n========== EMAIL DELIVERY ERROR ==========")
        print("Error Type:", type(error).__name__)
        print("Error Message:", str(error))
        traceback.print_exc()
        print("===========================================\n")

        raise


# =========================================================
# BACKGROUND EMAIL TASK
# =========================================================

def email_background_task(
    student,
    registration_id,
    ticket_pdf
):

    try:

        send_confirmation_email(
            student,
            registration_id,
            ticket_pdf
        )

    except Exception:

        print(
            "BACKGROUND EMAIL TASK FAILED:",
            registration_id
        )


# =========================================================
# ORGANIZER AUTHENTICATION
# =========================================================

def authenticate_organizer(api_key):

    configured_key = os.getenv("ORGANIZER_API_KEY")

    if not configured_key:

        raise HTTPException(
            status_code=503,
            detail="Organizer authentication is not configured."
        )

    if not api_key or not hmac.compare_digest(
        api_key,
        configured_key
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid organizer credentials."
        )


# =========================================================
# REGISTER STUDENT
# =========================================================

@app.post("/register")
def register_student(
    student: Registration,
    background_tasks: BackgroundTasks
):

    connection = None
    cursor = None

    qr_token = create_qr_token()

    try:

        connection = get_connection()
        cursor = connection.cursor()

        query = """
            INSERT INTO event_registrations
            (
                student_name,
                roll_no,
                department,
                year,
                email,
                phone,
                event_name,
                qr_token
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """

        values = (
            student.student_name,
            student.roll_no,
            student.department,
            student.year,
            str(student.email).strip().lower(),
            student.phone,
            student.event_name,
            qr_token
        )

        cursor.execute(
            query,
            values
        )

        connection.commit()

        registration_id = cursor.lastrowid

    except IntegrityError:

        if connection:
            connection.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "You have already registered for this event."
            )
        )

    except mysql.connector.Error as error:

        if connection:
            connection.rollback()

        print("DATABASE ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Database error while registering."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    student_data = {
        "student_name": student.student_name,
        "roll_no": student.roll_no,
        "department": student.department,
        "year": student.year,
        "email": str(student.email).strip().lower(),
        "phone": student.phone,
        "event_name": student.event_name,
        "qr_token": qr_token
    }

    try:

        ticket_pdf = generate_ticket(
            student_data,
            registration_id
        )

    except Exception as error:

        print("TICKET GENERATION ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail=(
                "Registration was saved, but ticket generation failed. "
                "Please contact the event administrator."
            )
        )

    background_tasks.add_task(
        email_background_task,
        student_data,
        registration_id,
        ticket_pdf
    )

    return {
        "message": "Registration successful!",
        "registration_id": registration_id,
        "email_sent": None,
        "email_status": "queued",
        "email_message": (
            "Your registration is confirmed. "
            "Your confirmation email is being sent."
        )
    }


# =========================================================
# GET REGISTRATION AND CREATE TOKEN FOR OLD RECORDS
# =========================================================

def get_registration(registration_id):

    connection = None
    cursor = None

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                id,
                student_name,
                roll_no,
                department,
                year,
                email,
                phone,
                event_name,
                qr_token
            FROM event_registrations
            WHERE id = %s
            """,
            (registration_id,)
        )

        registration = cursor.fetchone()

        if not registration:

            raise HTTPException(
                status_code=404,
                detail="Registration not found."
            )

        if not registration["qr_token"]:

            token = create_qr_token()

            cursor.execute(
                """
                UPDATE event_registrations
                SET qr_token = %s
                WHERE id = %s AND qr_token IS NULL
                """,
                (token, registration_id)
            )

            connection.commit()

            cursor.execute(
                """
                SELECT qr_token
                FROM event_registrations
                WHERE id = %s
                """,
                (registration_id,)
            )

            registration["qr_token"] = (
                cursor.fetchone()["qr_token"]
            )

        return registration

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# =========================================================
# ORGANIZER: VERIFY QR TOKEN
# =========================================================

@app.post("/organizer/verify")
def verify_ticket(
    request: QRVerificationRequest,
    x_organizer_key: str = FastAPIHeader(
        default=None,
        alias="X-Organizer-Key"
    )
):

    authenticate_organizer(x_organizer_key)

    connection = None
    cursor = None

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                id,
                student_name,
                roll_no,
                department,
                year,
                event_name,
                registered_at,
                checked_in_at
            FROM event_registrations
            WHERE qr_token = %s
            """,
            (request.token,)
        )

        registration = cursor.fetchone()

        if not registration:

            raise HTTPException(
                status_code=404,
                detail="Invalid ticket. Registration not found."
            )

        already_checked_in = (
            registration["checked_in_at"] is not None
        )

        return {
            "valid": True,
            "already_checked_in": already_checked_in,
            "message": (
                "This ticket has already been checked in."
                if already_checked_in
                else "Valid ticket. Check-in is available."
            ),
            "registration": {
                "registration_id": (
                    f"CC-{registration['id']:06d}"
                ),
                "student_name": registration["student_name"],
                "roll_no": registration["roll_no"],
                "department": registration["department"],
                "year": registration["year"],
                "event_name": registration["event_name"],
                "checked_in_at": (
                    registration["checked_in_at"].isoformat()
                    if already_checked_in
                    else None
                )
            }
        }

    except HTTPException:
        raise

    except mysql.connector.Error as error:

        print("VERIFICATION DATABASE ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Could not verify ticket."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# =========================================================
# ORGANIZER: CHECK IN ATTENDEE
# =========================================================

@app.post("/organizer/check-in")
def check_in_attendee(
    request: QRVerificationRequest,
    x_organizer_key: str = FastAPIHeader(
        default=None,
        alias="X-Organizer-Key"
    )
):

    authenticate_organizer(x_organizer_key)

    connection = None
    cursor = None

    try:

        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                id,
                student_name,
                roll_no,
                event_name,
                checked_in_at
            FROM event_registrations
            WHERE qr_token = %s
            """,
            (request.token,)
        )

        registration = cursor.fetchone()

        if not registration:

            raise HTTPException(
                status_code=404,
                detail="Invalid ticket."
            )

        if registration["checked_in_at"] is not None:

            raise HTTPException(
                status_code=409,
                detail="This attendee has already checked in."
            )

        cursor.execute(
            """
            UPDATE event_registrations
            SET checked_in_at = CURRENT_TIMESTAMP
            WHERE id = %s AND checked_in_at IS NULL
            """,
            (registration["id"],)
        )

        connection.commit()

        if cursor.rowcount != 1:

            raise HTTPException(
                status_code=409,
                detail="This ticket has already been checked in."
            )

        return {
            "success": True,
            "message": "Attendee checked in successfully!",
            "registration_id": (
                f"CC-{registration['id']:06d}"
            ),
            "student_name": registration["student_name"],
            "roll_no": registration["roll_no"],
            "event_name": registration["event_name"],
            "checked_in_at": datetime.now().isoformat()
        }

    except HTTPException:

        if connection:
            connection.rollback()

        raise

    except mysql.connector.Error as error:

        if connection:
            connection.rollback()

        print("CHECK-IN DATABASE ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Could not complete check-in."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# =========================================================
# ROOT ENDPOINT
# =========================================================

@app.get("/")
def home():

    return {
        "message": "CampusConnect API is running!",
        "status": "Online",
        "features": [
            "Event Registration",
            "PDF Ticket Generation",
            "QR Ticket Verification",
            "Secure Email OTP Ticket Retrieval",
            "Organizer Authentication",
            "Organizer Check-In",
            "Email Confirmation"
        ]
    }
