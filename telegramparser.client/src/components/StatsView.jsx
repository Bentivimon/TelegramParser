import React, { useState } from "react";

function StatsView({ apiKey, onBack, onSelectSender }) {
    const [authorStats, setAuthorStats] = useState([]);

    const fetchAuthorStats = async () => {
        try {
            const res = await fetch("/api/telegram/stats/senders", {
                method: "GET",
                headers: { "X-Api-Key": apiKey }
            });
            const data = await res.json();
            setAuthorStats(data);
        } catch (err) {
            console.error("Помилка отримання статистики:", err);
        }
    };

    const buttonStyle = {
        width: "100%", padding: "12px", marginTop: "10px",
        borderRadius: "8px", border: "none", backgroundColor: "#238636", color: "#fff"
    };
    const tableWrapperStyle = {
        marginTop: "20px", maxHeight: "400px", overflowY: "auto",
        overflowX: "auto", borderRadius: "8px"
    };
    const tableStyle = { width: "600px", borderCollapse: "collapse", backgroundColor: "#0d1117" };
    const thStyle = {
        position: "sticky", top: 0, backgroundColor: "#21262d",
        color: "#fff", padding: "10px", borderBottom: "1px solid #30363d"
    };

    return (
        <>
            <button style={{ ...buttonStyle, backgroundColor: "#444" }} onClick={onBack}>
                Назад у меню
            </button>

            <h3>Статистика авторів коментарів</h3>
            <button style={buttonStyle} onClick={fetchAuthorStats}>Отримати статистику</button>

            {authorStats.length > 0 && (
                <div style={tableWrapperStyle}>
                    <table style={tableStyle}>
                        <thead>
                            <tr>
                                <th style={thStyle}>SenderId</th>
                                <th style={thStyle}>UA Comments Count</th>
                                <th style={thStyle}>RU Comments Count</th>
                                <th style={thStyle}></th>
                            </tr>
                        </thead>
                        <tbody>
                            {authorStats.map((row, i) => (
                                <tr key={i} style={{ borderBottom: "1px solid #30363d" }}>
                                    <td style={{ padding: "10px", color: "#e6edf3" }}>{row.SenderId}</td>
                                    <td style={{ padding: "10px", color: "#e6edf3" }}>{row.UaCommentsCount}</td>
                                    <td style={{ padding: "10px", color: "#e6edf3" }}>{row.RuCommentsCount}</td>
                                    <td>
                                        <button
                                            style={{ ...buttonStyle, backgroundColor: "#555" }}
                                            onClick={() => onSelectSender(row.SenderId)}
                                        >
                                            Показати детальніше
                                        </button>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </>
    );
}

export default StatsView;