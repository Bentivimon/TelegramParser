import React, { useState, useEffect } from "react";

function SenderCommentsView({ senderId, apiKey, onBack }) {
    const [comments, setComments] = useState([]);
    const [order, setOrder] = useState("asc");
    const [country, setCountry] = useState("");

    const fetchComments = async () => {
        try {
            const params = new URLSearchParams();
            if (country) params.append("country", country);
            if (order) params.append("order", order);

            const res = await fetch(`/api/telegram/stats/senders/${senderId}/comments?${params.toString()}`, {
                headers: { "X-Api-Key": apiKey }
            });
            const data = await res.json();
            setComments(data);
        } catch (err) {
            console.error("Помилка отримання коментарів:", err);
        }
    };

    useEffect(() => {
        fetchComments();
    }, [senderId, apiKey, order, country]);

    const buttonStyle = {
        width: "100%", padding: "12px", marginTop: "10px",
        borderRadius: "8px", border: "none", backgroundColor: "#238636", color: "#fff"
    };
    const tableWrapperStyle = {
        marginTop: "20px", maxHeight: "400px", overflowY: "auto",
        overflowX: "auto", borderRadius: "8px"
    };
    const tableStyle = { width: "100%", borderCollapse: "collapse", backgroundColor: "#0d1117" };
    const thStyle = {
        position: "sticky", top: 0, backgroundColor: "#21262d",
        color: "#fff", padding: "10px", borderBottom: "1px solid #30363d"
    };
    const tdStyle = { padding: "10px", color: "#e6edf3", borderBottom: "1px solid #30363d" };

    return (
        <>
            <button style={{ ...buttonStyle, backgroundColor: "#444" }} onClick={onBack}>Назад</button>
            <h3>Коментарі автора {senderId}</h3>

            <div style={{ marginTop: "10px", marginBottom: "20px" }}>
                <label style={{ color: "#fff", marginRight: "10px" }}>Сортування (за датою):</label>
                <select value={order} onChange={(e) => setOrder(e.target.value)}>
                    <option value="asc">За зростанням</option>
                    <option value="desc">За спаданням</option>
                </select>

                <label style={{ color: "#fff", marginLeft: "20px", marginRight: "10px" }}>Країна:</label>
                <select value={country} onChange={(e) => setCountry(e.target.value)}>
                    <option value="">Всі</option>
                    <option value="UK">UK</option>
                    <option value="RU">RU</option>
                </select>
            </div>

            {comments.length > 0 && (
                <div style={tableWrapperStyle}>
                    <table style={tableStyle}>
                        <thead>
                            <tr>
                                <th style={thStyle}>ChannelUserName</th>
                                <th style={thStyle}>PostId</th>
                                <th style={thStyle}>CommentId</th>
                                <th style={thStyle}>CommentDate</th>
                                <th style={thStyle}>CommentText</th>
                                <th style={thStyle}>SenderId</th>
                                <th style={thStyle}>Country</th>
                            </tr>
                        </thead>
                        <tbody>
                            {comments.map((c, i) => (
                                <tr key={i}>
                                    <td style={tdStyle}>{c.ChannelUserName}</td>
                                    <td style={tdStyle}>{c.PostId}</td>
                                    <td style={tdStyle}>{c.CommentId}</td>
                                    <td style={tdStyle}>{c.CommentDate}</td>
                                    <td style={tdStyle}>{c.CommentText}</td>
                                    <td style={tdStyle}>{c.SenderId}</td>
                                    <td style={tdStyle}>{c.Country}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </>
    );
}

export default SenderCommentsView;