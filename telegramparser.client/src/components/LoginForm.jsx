import React, { useState, useEffect } from "react";
import QRCode from "react-qr-code";
import Menu from "./Menu";
import CommentsForm from "./CommentsForm";
import StatsView from "./StatsView";
import Analytics from "./Analytics";
import SenderCommentsView from "./SenderCommentsView";
import ExportForm from "./ExportForm";

function LoginForm() {
    const [step, setStep] = useState("login");
    const [sessionId, setSessionId] = useState(null);
    const [qrLink, setQrLink] = useState(null);
    const [statusMessage, setStatusMessage] = useState("");
    const [appId, setAppId] = useState("");
    const [appHash, setAppHash] = useState("");
    const [password, setPassword] = useState("");
    const [selectedSender, setSelectedSender] = useState(null);

    const API_KEY = import.meta.env.VITE_API_KEY || "***REMOVED***";

    // --- QR LOGIN ---
    const startQrLogin = async () => {
        if (!appId || !appHash) {
            setStatusMessage("❌ Введіть App ID та App Hash");
            return;
        }
        try {
            const res = await fetch("/api/telegram/qr/start", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Api-Key": API_KEY
                },
                body: JSON.stringify({ app_id: parseInt(appId), app_hash: appHash })
            });
            const data = await res.json();
            setSessionId(data.sessionId);

            if (data.status === "authorized") {
                setStatusMessage(`✅ Авторизація успішна (користувач: ${data.username})`);
                setStep("menu");
                return;
            }

            if (data.qrLink) {
                setQrLink(data.qrLink);
                setStatusMessage("📲 Скануйте QR у Telegram");
                setStep("qr");

                const confirmRes = await fetch("/api/telegram/qr/confirm", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-Api-Key": API_KEY
                    },
                    body: JSON.stringify({ sessionId: data.sessionId })
                });
                const confirmData = await confirmRes.json();
                if (confirmData.status === "authorized") {
                    setStatusMessage("✅ Авторизація успішна");
                    setStep("menu");
                } else if (confirmData.status === "need_password") {
                    setStatusMessage("🔒 Введіть пароль Telegram (2FA)");
                    setStep("password");
                } else {
                    setStatusMessage("⏳ Очікуємо підтвердження QR у Telegram…");
                    setStep("qr-check");
                }
            } else {
                setStatusMessage("❌ Невідомий статус авторизації");
            }
        } catch (err) {
            setStatusMessage(`Помилка: ${err.message}`);
        }
    };

    // --- SUBMIT PASSWORD ---
    const submitPassword = async () => {
        try {
            const res = await fetch("/api/telegram/qr/password", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Api-Key": API_KEY
                },
                body: JSON.stringify({ sessionId, password })
            });
            const data = await res.json();
            if (data.status === "authorized") {
                setStatusMessage("✅ Авторизація успішна");
                setStep("menu");
            } else {
                setStatusMessage(`❌ Помилка: ${data.message}`);
            }
        } catch (err) {
            setStatusMessage(`Помилка: ${err.message}`);
        }
    };

    // --- POLLING QR STATUS ---
    useEffect(() => {
        let interval;
        if (step === "qr-check" && sessionId) {
            interval = setInterval(async () => {
                try {
                    const res = await fetch(`/api/telegram/qr/check?sessionId=${sessionId}`, {
                        method: "POST",
                        headers: { "X-Api-Key": API_KEY }
                    });
                    const data = await res.json();
                    if (data.status === "authorized") {
                        setStatusMessage("✅ Авторизація успішна");
                        setStep("menu");
                        clearInterval(interval);
                    }
                } catch (err) {
                    console.error(err);
                }
            }, 3000);
        }
        return () => clearInterval(interval);
    }, [step, sessionId]);

    // --- STYLES ---
    const appStyle = { minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", backgroundColor: "#0d1117", color: "#e6edf3", fontFamily: "Segoe UI, sans-serif" };
    const containerStyle = { width: "100%", maxWidth: "600px", padding: "40px", borderRadius: "16px", backgroundColor: "#161b22", boxShadow: "0 8px 24px rgba(0,0,0,0.6)", textAlign: "center" };
    const inputStyle = { width: "100%", padding: "12px", margin: "12px 0", borderRadius: "8px", border: "1px solid #30363d", backgroundColor: "#0d1117", color: "#e6edf3", fontSize: "16px" };
    const buttonStyle = { width: "100%", padding: "12px", marginTop: "10px", borderRadius: "8px", border: "none", backgroundColor: "#238636", color: "#fff", fontSize: "16px", cursor: "pointer" };

    // --- RENDER ---
    return (
        <div style={appStyle}>
            <div style={containerStyle}>
                <h2 style={{ color: "#58a6ff", marginBottom: "20px" }}>Telegram Parser</h2>

                {step === "login" && (
                    <>
                        <h3>Введіть App ID</h3>
                        <input style={inputStyle} value={appId} onChange={e => setAppId(e.target.value)} placeholder="App ID" />
                        <h3>Введіть App Hash</h3>
                        <input style={inputStyle} value={appHash} onChange={e => setAppHash(e.target.value)} placeholder="App Hash" />
                        <button style={buttonStyle} onClick={startQrLogin}>Увійти через QR</button>
                    </>
                )}

                {step === "qr" && qrLink && (
                    <>
                        <h3>Скануйте QR у Telegram</h3>
                        <QRCode value={qrLink} size={256} bgColor="#161b22" fgColor="#58a6ff" />
                        <p>Відкрийте Telegram → Налаштування → Пристрої → Сканувати QR</p>
                    </>
                )}

                {step === "password" && (
                    <>
                        <h3>Введіть пароль Telegram (2FA)</h3>
                        <input
                            style={inputStyle}
                            type="password"
                            value={password}
                            onChange={e => setPassword(e.target.value)}
                            placeholder="Пароль"
                        />
                        <button style={buttonStyle} onClick={submitPassword}>Підтвердити</button>
                    </>
                )}

                {step === "menu" && <Menu onSelect={setStep} />}
                {step === "comments" && <CommentsForm apiKey={API_KEY} sessionId={sessionId} onBack={() => setStep("menu")} />}
                {step === "analytics" && <Analytics onBack={() => setStep("menu")} />}
                {step === "stats" && (
                    <StatsView
                        apiKey={API_KEY}
                        onBack={() => setStep("menu")}
                        onSelectSender={(id) => {
                            setSelectedSender(id);
                            setStep("senderComments");
                        }}
                    />
                )}
                {step === "senderComments" && (
                    <SenderCommentsView
                        senderId={selectedSender}
                        apiKey={API_KEY}
                        onBack={() => setStep("stats")}
                    />
                )}
                {step === "export" && <ExportForm apiKey={API_KEY} onBack={() => setStep("menu")} />}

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