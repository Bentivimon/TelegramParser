import React, { useState } from "react";
import Menu from "./Menu";
import CommentsForm from "./CommentsForm";
import StatsView from "./StatsView";

function LoginForm() {
    const [step, setStep] = useState("phone");
    const [phone, setPhone] = useState("");
    const [code, setCode] = useState("");
    const [password, setPassword] = useState("");
    const [sessionId, setSessionId] = useState(null);
    const [statusMessage, setStatusMessage] = useState("");

    const API_KEY = import.meta.env.VITE_API_KEY || "***REMOVED***";

    const startLogin = async () => {
        const phoneRegex = /^\+\d{10,15}$/;
        if (!phoneRegex.test(phone)) {
            setStatusMessage("❌ Невірний формат телефону. Використовуйте формат +380XXXXXXXXX");
            return;
        }

        try {
            const res = await fetch("/api/TelegramParser/start", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Api-Key": API_KEY
                },
                body: JSON.stringify(phone),
            });
            const data = await res.json();
            setSessionId(data.sessionId);
            setStatusMessage(`Статус: ${data.status}`);

            if (data.status === "need_code") setStep("code");
            else if (data.status === "need_password") setStep("password");
            else if (data.status === "authorized") setStep("menu");
        } catch (err) {
            setStatusMessage(`Помилка: ${err.message}`);
        }
    };

    const verifyCode = async () => {
        try {
            const res = await fetch(`/api/TelegramParser/verify?sessionId=${sessionId}`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Api-Key": API_KEY
                },
                body: JSON.stringify(code),
            });
            const data = await res.json();
            setStatusMessage(`Статус: ${data.status}`);

            if (data.status === "need_password") setStep("password");
            else if (data.status === "authorized") setStep("menu");
        } catch (err) {
            setStatusMessage(`Помилка: ${err.message}`);
        }
    };

    const verifyPassword = async () => {
        try {
            const res = await fetch(`/api/TelegramParser/password?sessionId=${sessionId}`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Api-Key": API_KEY
                },
                body: JSON.stringify(password),
            });
            const data = await res.json();
            setStatusMessage(`Статус: ${data.status}`);

            if (data.status === "authorized") setStep("menu");
        } catch (err) {
            setStatusMessage(`Помилка: ${err.message}`);
        }
    };

    const appStyle = {
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: "#0d1117",
        color: "#e6edf3",
        fontFamily: "Segoe UI, sans-serif",
    };

    const containerStyle = {
        width: "100%",
        maxWidth: "600px",
        padding: "40px",
        borderRadius: "16px",
        backgroundColor: "#161b22",
        boxShadow: "0 8px 24px rgba(0,0,0,0.6)",
        textAlign: "center",
    };

    const inputStyle = {
        width: "100%",
        padding: "12px",
        margin: "12px 0",
        borderRadius: "8px",
        border: "1px solid #30363d",
        backgroundColor: "#0d1117",
        color: "#e6edf3",
        fontSize: "16px",
        boxSizing: "border-box",
    };

    const buttonStyle = {
        width: "100%",
        padding: "12px",
        marginTop: "10px",
        borderRadius: "8px",
        border: "none",
        backgroundColor: "#238636",
        color: "#fff",
        fontSize: "16px",
        cursor: "pointer",
        transition: "background 0.3s",
        boxSizing: "border-box",
        display: "block",
    };

    return (
        <div style={appStyle}>
            <div style={containerStyle}>
                <h2 style={{ color: "#58a6ff", marginBottom: "20px" }}>Telegram Parser</h2>

                {step === "phone" && (
                    <>
                        <h3>Введіть номер телефону</h3>
                        <input style={inputStyle} value={phone} onChange={e => setPhone(e.target.value)} placeholder="+380..." />
                        <button style={buttonStyle} onClick={startLogin}>Надіслати код</button>
                    </>
                )}

                {step === "code" && (
                    <>
                        <h3>Введіть код з Telegram</h3>
                        <input style={inputStyle} value={code} onChange={e => setCode(e.target.value)} placeholder="12345" />
                        <button style={buttonStyle} onClick={verifyCode}>Авторизуватися</button>
                    </>
                )}

                {step === "password" && (
                    <>
                        <h3>Введіть пароль 2FA</h3>
                        <input type="password" style={inputStyle} value={password} onChange={e => setPassword(e.target.value)} placeholder="Пароль" />
                        <button style={buttonStyle} onClick={verifyPassword}>Авторизуватися</button>
                    </>
                )}

                {step === "menu" && <Menu onSelect={setStep} />}
                {step === "comments" && <CommentsForm apiKey={API_KEY} sessionId={sessionId} onBack={() => setStep("menu")} />}
                {step === "stats" && <StatsView apiKey={API_KEY} onBack={() => setStep("menu")} />}

                {statusMessage && (
                    <div style={{ marginTop: "20px", color: "#58a6ff", fontWeight: "bold" }}>
                        {statusMessage}
                    </div>
                )}
            </div>
        </div>
    );
}

export default LoginForm;