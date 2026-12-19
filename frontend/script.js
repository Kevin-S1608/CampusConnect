
// ==========================================
// CAMPUSCONNECT - COLLEGE EVENT REGISTRATION
// ==========================================

const API = "https://campusconnect-az6p.onrender.com/";

// Secure token stays in memory only.
// Never store it in localStorage or sessionStorage.
let ticketAccessToken = null;


// ==========================================
// HELPER: READ SERVER RESPONSE
// ==========================================

async function readResponse(response) {

    const contentType = response.headers.get("content-type") || "";

    if (contentType.includes("application/json")) {
        return await response.json();
    }

    return null;
}


// ==========================================
// FUNCTION 1: REGISTER STUDENT
// ==========================================

async function registerStudent(event) {

    event.preventDefault();

    const message = document.getElementById("registrationMessage");
    const button = document.getElementById("registerButton");
    const ticket = document.getElementById("registrationTicket");
    const downloadButton = document.getElementById("downloadTicketButton");

    ticket.hidden = true;
    downloadButton.hidden = true;

    const student = {

        student_name: document.getElementById("student_name").value.trim(),
        roll_no: document.getElementById("roll_no").value.trim(),
        department: document.getElementById("department").value,
        year: Number(document.getElementById("year").value),
        email: document.getElementById("email").value.trim(),
        phone: document.getElementById("phone").value.trim(),
        event_name: document.getElementById("event_name").value

    };

    try {

        button.disabled = true;
        button.innerText = "Registering...";

        message.innerText = "Processing your registration...";
        message.style.color = "#fde68a";

        const response = await fetch(API + "/register", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify(student)

        });

        const data = await readResponse(response);

        if (!response.ok) {

            throw new Error(
                data?.detail || "Registration failed!"
            );

        }

        message.innerText =
            "🎉 Registration successful! ID: " + data.registration_id;

        message.style.color = "#86efac";


        // DIGITAL TICKET PREVIEW

        const ticketFields = {

            ticketName: student.student_name,
            ticketRoll: student.roll_no,
            ticketDepartment: student.department,
            ticketYear: "Year " + student.year,
            ticketEvent: student.event_name,
            ticketId: "#" + String(data.registration_id).padStart(4, "0")

        };

        Object.entries(ticketFields).forEach(([id, value]) => {

            const element = document.getElementById(id);

            if (element) {
                element.textContent = value;
            }

        });


        // EMAIL STATUS

        const emailStatus = document.getElementById("ticketEmailStatus");

        if (emailStatus) {

            if (data.email_status === "queued") {

                emailStatus.textContent =
                    "📧 CONFIRMATION EMAIL IS BEING SENT";

                emailStatus.style.color = "#fde68a";

            } else if (data.email_sent === true) {

                emailStatus.textContent =
                    "📧 CONFIRMATION EMAIL + PDF TICKET SENT";

                emailStatus.style.color = "#86efac";

            } else if (data.email_sent === false) {

                emailStatus.textContent =
                    "⚠️ EMAIL DELIVERY FAILED — USE SECURE TICKET LOOKUP";

                emailStatus.style.color = "#fca5a5";

            } else {

                emailStatus.textContent =
                    "📧 EMAIL STATUS IS BEING UPDATED";

                emailStatus.style.color = "#fde68a";

            }

        }


        // SECURE TICKET RETRIEVAL LINK

        downloadButton.href = "#management";

        downloadButton.textContent =
            "🔐 RETRIEVE YOUR TICKET SECURELY";

        downloadButton.hidden = false;


        // SHOW DIGITAL TICKET

        ticket.hidden = false;

        ticket.scrollIntoView({

            behavior: "smooth",
            block: "nearest"

        });


        // RESET REGISTRATION FORM

        document.getElementById("registrationForm").reset();

    } catch (error) {

        message.innerText = "⚠️ " + error.message;
        message.style.color = "#fca5a5";

    } finally {

        button.disabled = false;
        button.innerText = "Complete Registration →";

    }

}


// ==========================================
// FUNCTION 2: REQUEST EMAIL OTP
// ==========================================

async function requestTicketOtp() {

    const emailInput = document.getElementById("ticketLookupEmail");
    const button = document.getElementById("sendTicketOtpButton");
    const message = document.getElementById("ticketLookupMessage");
    const otpSection = document.getElementById("ticketOtpSection");
    const result = document.getElementById("secureTicketResult");

    const email = emailInput.value.trim();

    if (!email || !emailInput.checkValidity()) {

        message.textContent =
            "⚠️ Please enter a valid email address.";

        message.style.color = "#fca5a5";

        return;

    }

    try {

        button.disabled = true;
        button.textContent = "Sending...";

        message.textContent =
            "Sending your verification code...";

        message.style.color = "#fde68a";

        // Invalidate any previous token in this page.
        ticketAccessToken = null;

        otpSection.hidden = true;
        result.hidden = true;

        const response = await fetch(API + "/ticket/request-otp", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({
                email: email
            })

        });

        const data = await readResponse(response);

        if (!response.ok) {

            throw new Error(
                data?.detail || "Unable to send verification code."
            );

        }

        message.textContent =
            data?.message ||
            "If a registration matches this email, a verification code will be sent.";

        message.style.color = "#86efac";

        otpSection.hidden = false;

        document.getElementById("ticketOtp").value = "";

    } catch (error) {

        message.textContent = "⚠️ " + error.message;
        message.style.color = "#fca5a5";

    } finally {

        button.disabled = false;
        button.textContent = "Send OTP →";

    }

}


// ==========================================
// FUNCTION 3: VERIFY EMAIL OTP
// ==========================================

async function verifyTicketOtp() {

    const email = document
        .getElementById("ticketLookupEmail")
        .value.trim();

    const otpInput = document.getElementById("ticketOtp");

    const otp = otpInput.value.trim();

    const button = document.getElementById("verifyTicketOtpButton");

    const message = document.getElementById("ticketLookupMessage");

    const result = document.getElementById("secureTicketResult");

    if (!/^[0-9]{6}$/.test(otp)) {

        message.textContent =
            "⚠️ Please enter a valid six-digit verification code.";

        message.style.color = "#fca5a5";

        return;

    }

    try {

        button.disabled = true;
        button.textContent = "Verifying...";

        message.textContent =
            "Verifying your email address...";

        message.style.color = "#fde68a";

        result.hidden = true;

        const response = await fetch(API + "/ticket/verify-otp", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({

                email: email,
                otp: otp

            })

        });

        const data = await readResponse(response);

        if (!response.ok) {

            throw new Error(
                data?.detail || "Email verification failed."
            );

        }

        if (!data?.access_token) {

            throw new Error(
                "The server did not return a secure access token."
            );

        }


        // STORE TOKEN IN MEMORY

        ticketAccessToken = data.access_token;


        // CLEAR OTP INPUT

        otpInput.value = "";


        // DISPLAY SUCCESS

        message.textContent =
            "✓ Email successfully verified! Your ticket is ready.";

        message.style.color = "#86efac";

        result.hidden = false;

        result.scrollIntoView({

            behavior: "smooth",
            block: "nearest"

        });

    } catch (error) {

        message.textContent = "⚠️ " + error.message;
        message.style.color = "#fca5a5";

    } finally {

        button.disabled = false;
        button.textContent = "Verify →";

    }

}


// ==========================================
// FUNCTION 4: SECURE PDF TICKET DOWNLOAD
// ==========================================

async function downloadSecureTicket(event) {

    event.preventDefault();

    const button = document.getElementById("secureTicketDownload");

    const message = document.getElementById("ticketLookupMessage");

    if (!ticketAccessToken) {

        message.textContent =
            "⚠️ Please verify your email again before downloading.";

        message.style.color = "#fca5a5";

        return;

    }

    try {

        button.style.pointerEvents = "none";

        button.textContent = "Preparing your ticket...";

        message.textContent =
            "Generating your secure PDF ticket...";

        message.style.color = "#fde68a";


        // SAVE TOKEN LOCALLY IN THIS FUNCTION ONLY

        const currentToken = ticketAccessToken;

        // One-time token: don't allow another download attempt
        // using the same token.
        ticketAccessToken = null;


        const response = await fetch(

            API + "/ticket/secure-download/" +
            encodeURIComponent(currentToken),

            {
                method: "GET",
                headers: {
                    "Accept": "application/pdf"
                }
            }

        );


        if (!response.ok) {

            const data = await readResponse(response);

            throw new Error(
                data?.detail ||
                "Ticket download failed. Please verify your email again."
            );

        }


        // CHECK PDF RESPONSE

        const contentType = response.headers.get("content-type") || "";

        if (!contentType.includes("application/pdf")) {

            throw new Error(
                "The server did not return a valid PDF ticket."
            );

        }


        // GET PDF FILE

        const blob = await response.blob();

        const pdfURL = URL.createObjectURL(blob);


        // CREATE TEMPORARY DOWNLOAD LINK

        const temporaryLink = document.createElement("a");

        temporaryLink.href = pdfURL;

        temporaryLink.download = "CampusConnect_Ticket.pdf";

        document.body.appendChild(temporaryLink);

        temporaryLink.click();

        temporaryLink.remove();


        // RELEASE TEMPORARY PDF URL

        setTimeout(() => {

            URL.revokeObjectURL(pdfURL);

        }, 1000);


        message.textContent =
            "🎉 Your CampusConnect ticket has been downloaded successfully!";

        message.style.color = "#86efac";

        button.textContent = "✓ TICKET DOWNLOADED";

    } catch (error) {

        message.textContent = "⚠️ " + error.message;

        message.style.color = "#fca5a5";

        button.textContent = "↓ DOWNLOAD YOUR TICKET";

    } finally {

        button.style.pointerEvents = "auto";

    }

}


// ==========================================
// FUNCTION 5: INITIALIZE DOWNLOAD BUTTON
// ==========================================

document.addEventListener("DOMContentLoaded", () => {

    const downloadButton =
        document.getElementById("secureTicketDownload");

    if (downloadButton) {

        downloadButton.addEventListener(
            "click",
            downloadSecureTicket
        );

    }

});


// ==========================================
// FUNCTION 6: SAFE HTML DISPLAY
// ==========================================

function escapeHTML(value) {

    return String(value).replace(/[&<>"']/g, character => ({

        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"

    })[character]);

}
