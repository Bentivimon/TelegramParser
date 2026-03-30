import React, { useState } from "react";
import Papa from "papaparse";

function TelegramUI() {
    const [phone, setPhone] = useState("");
    const [code, setCode] = useState("");
    const [password, setPassword] = useState("");
    const [step, setStep] = useState("phone");
    const [channel, setChannel] = useState("");
    const [posts, setPosts] = useState([]);
    const [sessionId, setSessionId] = useState(null);
    const [postCount, setPostCount] = useState(10);
    const [commentCount, setCommentCount] = useState(5);
    const [country, setCountry] = useState("UK"); // новий стейт
    const [statusMessage, setStatusMessage] = useState("");

    const API_KEY = import.meta.env.VITE_API_KEY || "***REMOVED***";

    const startLogin = async () => {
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
        else if (data.status === "authorized") setStep("channel");
    };

    const verifyCode = async () => {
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
        else if (data.status === "authorized") setStep("channel");
    };

    const verifyPassword = async () => {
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

        if (data.status === "authorized") setStep("channel");
    };

    const fetchPosts = async () => {
        const url = `/api/TelegramParser/comments/channel/${channel}?sessionId=${sessionId}&posts=${postCount}&comments=${commentCount}&country=${country}`;
        const res = await fetch(url, { headers: { "X-Api-Key": API_KEY } });
        const csvText = await res.text();

        const parsed = Papa.parse(csvText, { header: false });
        setPosts(parsed.data);
    };

    // 🎨 Стилі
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

    const tableStyle = {
        marginTop: "20px",
        width: "100%",
        borderCollapse: "collapse",
        backgroundColor: "#0d1117",
        borderRadius: "8px",
        overflow: "hidden",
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

                {step === "channel" && (
                    <>
                        <h3>Введіть назву каналу</h3>
                        <input style={inputStyle} value={channel} onChange={e => setChannel(e.target.value)} placeholder="channelName" />

                        <h3>Кількість постів</h3>
                        <input type="number" style={inputStyle} value={postCount} onChange={e => setPostCount(e.target.value)} />

                        <h3>Кількість коментарів</h3>
                        <input type="number" style={inputStyle} value={commentCount} onChange={e => setCommentCount(e.target.value)} />

                        <h3>Країна</h3>
                        <select style={inputStyle} value={country} onChange={e => setCountry(e.target.value)}>
                            <option value="UK">UK</option>
                            <option value="RU">RU</option>
                        </select>

                        <button style={buttonStyle} onClick={fetchPosts}>Отримати пости</button>

                        {posts.length > 0 && (
                            <table style={tableStyle}>
                                <thead style={{ backgroundColor: "#21262d", color: "#fff" }}>
                                    <tr>
                                        {posts[0].map((col, i) => <th key={i} style={{ padding: "10px", borderBottom: "1px solid #30363d" }}>{col}</th>)}
                                    </tr>
                                </thead>
                                <tbody>
                                    {posts.slice(1).map((row, i) => (
                                        <tr key={i} style={{ borderBottom: "1px solid #30363d" }}>
                                            {row.map((cell, j) => <td key={j} style={{ padding: "10px", color: "#e6edf3" }}>{cell}</td>)}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        )}
                    </>
                )}

                {statusMessage && <div style={{ marginTop: "20px", color: "#58a6ff", fontWeight: "bold" }}>{statusMessage}</div>}
            </div>
        </div>
    );
}

export default TelegramUI;