import React, { useState } from "react";
import LoginForm from "./components/LoginForm";

function App() {
    const [authorized, setAuthorized] = useState(false);
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [error, setError] = useState("");

    // значення можна винести в .env або конфіг
    const CONFIG_USER = import.meta.env.VITE_APP_USER || "admin";
    const CONFIG_PASS = import.meta.env.VITE_APP_PASS || "secret123";

    const handleLogin = () => {
        if (username === CONFIG_USER && password === CONFIG_PASS) {
            setAuthorized(true);
            setError("");
        } else {
            setError("❌ Невірний логін або пароль");
        }
    };

    return (
        <div
            style={{
                display: "grid",
                placeItems: "center",
                height: "100vh",
                margin: 0,
                textAlign: "center",
                backgroundColor: "#0d1117",
                color: "#e6edf3",
                fontFamily: "Segoe UI, sans-serif"
            }}
        >
            {!authorized ? (
                <div style={{ backgroundColor: "#161b22", padding: "40px", borderRadius: "16px" }}>
                    <h2 style={{ color: "#58a6ff" }}>Авторизація</h2>
                    <input
                        style={{ width: "100%", padding: "12px", margin: "12px 0", borderRadius: "8px", border: "1px solid #30363d", backgroundColor: "#0d1117", color: "#e6edf3" }}
                        placeholder="Логін"
                        value={username}
                        onChange={e => setUsername(e.target.value)}
                    />
                    <input
                        type="password"
                        style={{ width: "100%", padding: "12px", margin: "12px 0", borderRadius: "8px", border: "1px solid #30363d", backgroundColor: "#0d1117", color: "#e6edf3" }}
                        placeholder="Пароль"
                        value={password}
                        onChange={e => setPassword(e.target.value)}
                    />
                    <button
                        style={{ width: "100%", padding: "12px", marginTop: "10px", borderRadius: "8px", border: "none", backgroundColor: "#238636", color: "#fff", fontSize: "16px", cursor: "pointer" }}
                        onClick={handleLogin}
                    >
                        Увійти
                    </button>
                    {error && <div style={{ marginTop: "10px", color: "#f85149" }}>{error}</div>}
                </div>
            ) : (
                <LoginForm />
            )}
        </div>
    );
}

export default App;
