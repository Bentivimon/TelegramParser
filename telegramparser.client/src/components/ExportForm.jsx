import React, { useState } from "react";

function ExportForm({ apiKey, onBack }) {
    const [senderIds, setSenderIds] = useState("");
    const [country, setCountry] = useState("Both");
    const [loading, setLoading] = useState(false);

    const buttonStyle = { width: "100%", padding: "12px", marginTop: "10px", borderRadius: "8px", border: "none", backgroundColor: "#238636", color: "#fff" };

    const handleExport = async () => {
        setLoading(true);
        try {
            const res = await fetch("/api/telegram/comments/export_excel", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Api-Key": apiKey
                },
                body: JSON.stringify({
                    senderIds: senderIds.split(",").map(id => parseInt(id.trim())).filter(id => !isNaN(id)),
                    country
                })
            });

            // читаємо як Blob (Excel файл)
            const blob = await res.blob();

            // беремо ім’я файлу з заголовка Content-Disposition
            const disposition = res.headers.get("Content-Disposition");
            let filename = "comments_export.xlsx";
            if (disposition && disposition.includes("filename=")) {
                filename = disposition.split("filename=")[1];
            }

            // створюємо посилання для завантаження
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = filename;
            a.click();
            window.URL.revokeObjectURL(url);
        } catch (err) {
            console.error("Помилка експорту:", err);
        } finally {
            setLoading(false);
        }
    };

    return (
        <>
            <button style={{ ...buttonStyle, backgroundColor: "#444" }} onClick={onBack}>Назад у меню</button>
            <h3>Експорт коментарів у Excel</h3>

            <h4>Sender IDs (через кому)</h4>
            <input
                value={senderIds}
                onChange={e => setSenderIds(e.target.value)}
                placeholder="12345, 67890"
                style={{ width: "100%", padding: "10px", marginTop: "10px" }}
            />

            <h4>Країна</h4>
            <select value={country} onChange={e => setCountry(e.target.value)}>
                <option value="Both">Всі</option>
                <option value="UK">UK</option>
                <option value="RU">RU</option>
            </select>

            <button style={buttonStyle} onClick={handleExport} disabled={loading}>
                {loading ? "Експорт..." : "Експортувати"}
            </button>
        </>
    );
}

export default ExportForm;
