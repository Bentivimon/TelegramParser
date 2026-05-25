import React, { useState } from "react";
import Papa from "papaparse";

function CommentsForm({ apiKey, sessionId, onBack }) {
    const [channel, setChannel] = useState("");
    const [postCount, setPostCount] = useState(10);
    const [commentCount, setCommentCount] = useState(5);
    const [country, setCountry] = useState("UK");
    const [posts, setPosts] = useState([]);
    const [loading, setLoading] = useState(false);

    const fetchPosts = async () => {
        setLoading(true);
        const url = `/api/telegram/comments/channel/${channel}?sessionId=${sessionId}&posts=${postCount}&comments=${commentCount}&country=${country}`;
        try {
            const res = await fetch(url, { headers: { "X-Api-Key": apiKey } });
            const csvText = await res.text();
            const parsed = Papa.parse(csvText, { header: true, skipEmptyLines: true });

            console.log("Parsed headers:", parsed.meta.fields);
            console.log("Parsed data:", parsed.data);

            setPosts(parsed.data.filter(row => Object.keys(row).length > 0));
        } catch (err) {
            console.error("Помилка отримання постів:", err);
        } finally {
            setLoading(false);
        }
    };

    const buttonStyle = { width: "100%", padding: "12px", marginTop: "10px", borderRadius: "8px", border: "none", backgroundColor: "#238636", color: "#fff" };
    const tableWrapperStyle = { marginTop: "20px", maxHeight: "400px", overflowY: "auto", overflowX: "auto", borderRadius: "8px" };
    const tableStyle = { width: "100%", borderCollapse: "collapse", backgroundColor: "#0d1117" };
    const thStyle = { position: "sticky", top: 0, backgroundColor: "#21262d", color: "#fff", padding: "10px", borderBottom: "1px solid #30363d" };
    const tdStyle = { padding: "10px", color: "#e6edf3", borderBottom: "1px solid #30363d" };

    return (
        <>
            <button
                style={{ ...buttonStyle, backgroundColor: "#444" }}
                onClick={onBack}
                disabled={loading}
            >
                Назад у меню
            </button>

            <h3>Введіть назву каналу</h3>
            <input
                value={channel}
                onChange={e => setChannel(e.target.value)}
                placeholder="channelName"
                disabled={loading}
            />
            <h3>Кількість постів</h3>
            <input
                type="number"
                value={postCount}
                onChange={e => setPostCount(e.target.value)}
                disabled={loading}
            />
            <h3>Кількість коментарів</h3>
            <input
                type="number"
                value={commentCount}
                onChange={e => setCommentCount(e.target.value)}
                disabled={loading}
            />
            <h3>Країна</h3>
            <select
                value={country}
                onChange={e => setCountry(e.target.value)}
                disabled={loading}
            >
                <option value="UK">UK</option>
                <option value="RU">RU</option>
            </select>

            <button style={buttonStyle} onClick={fetchPosts} disabled={loading}>
                {loading ? "Завантаження..." : "Отримати пости"}
            </button>

            {posts.length > 0 && Object.keys(posts[0]).length > 0 && (
                <div style={tableWrapperStyle}>
                    <table style={tableStyle}>
                        <thead>
                            <tr>
                                {Object.keys(posts[0]).map((col, i) => (
                                    <th key={i} style={thStyle}>{col}</th>
                                ))}
                            </tr>
                        </thead>
                        <tbody>
                            {posts.map((row, i) => (
                                <tr key={i}>
                                    {Object.values(row).map((cell, j) => (
                                        <td key={j} style={tdStyle}>{cell}</td>
                                    ))}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </>
    );
}

export default CommentsForm;