# ⚡ CampusConnect — One Campus. Endless Energy.

<p align="center">
  <strong>A Full-Stack Campus Event Registration & Digital Ticket Verification Platform</strong>
</p>

<p align="center">
  <a href="https://campusconnect-website.onrender.com">🌐 Live Website</a> •
  <a href="https://github.com/Kevin-S1608/CampusConnect">💻 GitHub Repository</a> •
  <a href="https://campusconnect-az6p.onrender.com/docs">📚 API Documentation</a>
</p>

---

## 🚀 About the Project

**CampusConnect** is a full-stack event registration and digital ticket management platform designed to simplify campus event experiences.

It provides students with a convenient way to register for events, receive digital PDF tickets, and verify their registrations using QR codes.

Built with a Python FastAPI backend and a responsive web frontend, CampusConnect brings registration, ticket generation, email communication, and verification together in one platform.

**One Campus. Endless Energy. ⚡**

## ✨ Key Features

- 📝 **Student Registration** — Register for campus events through an online form.
- 🎟️ **Digital PDF Tickets** — Generate downloadable event tickets.
- 📱 **QR Code Verification** — Verify ticket authenticity through a public verification page.
- 📧 **Email Confirmation** — Send registration confirmation emails.
- 🔐 **Secure OTP Workflow** — OTP-based access for retrieving tickets.
- 🛡️ **Organizer Authentication** — Protected organizer verification endpoints.
- ✅ **Ticket Check-In** — Support event entry verification and duplicate check-in prevention.
- 🌐 **Live Deployment** — Publicly accessible frontend and backend.

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, FastAPI |
| Database | MySQL |
| PDF Generation | ReportLab |
| QR Code | qrcode, Pillow |
| Email Service | Resend API |
| Deployment | Render |
| API Documentation | FastAPI / Swagger UI |


## 🌐 Live Website Preview

<p align="center">
  <img src="homepage.jpg" alt="CampusConnect homepage" width="100%">
</p>

## 🏗️ Project Structure

```text
CampusConnect/
│
├── backend/
│   ├── database.py
│   ├── main.py
│   └── requirements.txt
│
├── frontend/
│   ├── festival-bg.png
│   ├── index.html
│   ├── script.js
│   └── style.css
│
├── homepage.jpg
├── .env.example
└── .gitignore
```

## ⚙️ Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/Kevin-S1608/CampusConnect.git
cd CampusConnect
```

### 2. Set up the Python environment

```bash
cd backend
python -m venv myvenv
```

Activate the environment:

**Windows**
```bash
myvenv\Scripts\activate
```

**Linux / macOS**
```bash
source myvenv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file using `.env.example` as a reference.

Configure the required database, email, authentication, and public application URL settings.

Never commit real credentials or API keys.

### 5. Start the backend

```bash
uvicorn main:app --reload
```

Open the API documentation:

```text
http://127.0.0.1:8000/docs
```

### 6. Launch the frontend

Open `frontend/index.html` in a browser or serve the frontend using a local development server.

Configure the frontend API URL to point to your backend.

## 🌍 Live Deployment

| Service | Link |
|---|---|
| CampusConnect Website | https://campusconnect-website.onrender.com |
| Backend API | https://campusconnect-az6p.onrender.com |
| API Documentation | https://campusconnect-az6p.onrender.com/docs |

## 🧪 Deployment Validation

The deployed application has been tested for:

- Successful student registration through the live website.
- Successful backend registration API responses.
- PDF ticket generation.
- Public QR-based ticket verification.
- Live frontend-to-backend communication.

## 🔒 Security

- Environment variables are used for sensitive configuration.
- Organizer endpoints use authentication.
- OTP-based ticket retrieval includes expiry and attempt controls.
- Public ticket verification does not expose personal registration information.

## 🎯 Project Goal

The goal of CampusConnect is to make campus event participation more accessible and organized through a simple, reliable digital registration and ticketing experience.

## 👨‍💻 Developer

**S Kevin Sundar**

B.Tech — Artificial Intelligence & Data Science

GitHub: [Kevin-S1608](https://github.com/Kevin-S1608)

---

<p align="center">
  <strong>⚡ CAMPUSCONNECT</strong><br>
  One Campus. Endless Energy.
</p>