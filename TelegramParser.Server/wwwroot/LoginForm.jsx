import React, { useState } from "react";

function LoginForm() {
    const [phone, setPhone] = useState("");
    const [code, setCode] = useState("");
    const [step, setStep] = useState("phone");

    const startLogin = async () => {
        await fetch("/api/TelegramAuth/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(phone),
        });
        setStep("code");
    };

    const verifyCode = async () => {
        const res = await fetch("/api/TelegramAuth/verify", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(code),
        });
        const data = await res.text();
        alert(data);
    };

    return (
        <div>
            {step === "phone" && (
                <>
                    <h3>Введіть номер телефону</h3>
                    <input value={phone} onChange={e => setPhone(e.target.value)} />
                    <button onClick={startLogin}>Надіслати код</button>
                </>
            )}
            {step === "code" && (
                <>
                    <h3>Введіть код з Telegram</h3>
                    <input value={code} onChange={e => setCode(e.target.value)} />
                    <button onClick={verifyCode}>Авторизуватися</button>
                </>
            )}
        </div>
    );
}

export default LoginForm;