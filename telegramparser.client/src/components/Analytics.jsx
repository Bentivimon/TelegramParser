import React, { useEffect, useState } from "react";

function Analytics({ onBack }) {
    const containerStyle = { padding: "12px" };
    const imagesGridStyle = { display: "flex", flexWrap: "wrap", gap: "12px", marginTop: "12px", justifyContent: "center", alignItems: "flex-start" };
    const imageCardStyle = { border: "1px solid #e1e4e8", borderRadius: "8px", padding: "8px", background: "#fff" };
    const buttonStyle = { width: "100%", padding: "12px", marginBottom: "12px", borderRadius: "8px", border: "none", backgroundColor: "#444", color: "#fff" };

    const [images, setImages] = useState([]); // { name, url, source, run }
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);

    useEffect(() => {
        let cancelled = false;
        const objectUrls = [];

        async function loadResults() {
            console.log("Analytics: loadResults start");
            setLoading(true);
            setError(null);
            try {
                const sources = [
                    { base: "/analytics1", name: "results" },
                    { base: "/analytics2", name: "results" }
                ];

                const allFetched = [];

                for (const src of sources) {
                    console.log(`Analytics: fetching source ${src.base}`);
                    try {
                        const res = await fetch(`${src.base}/results`, { headers: { ApiToken: "***REMOVED***" } });
                        if (!res.ok) {
                            console.warn(`Failed to fetch results from ${src.base}: ${res.status}`);
                            continue;
                        }
                        const json = await res.json();

                        const files = Array.isArray(json?.files) ? json.files : [];
                        const runOrFolder = json?.folder ?? json?.latest_run ?? "";

                        const imageFiles = files.filter(f => /\.(png|jpg|jpeg|gif)$/i.test(f));

                        const fetched = await Promise.all(imageFiles.map(async (name) => {
                            try {
                                const fileRes = await fetch(`${src.base}/results/${encodeURIComponent(name)}`, { headers: { ApiToken: "***REMOVED***" } });
                                if (!fileRes.ok) {
                                    return { name, url: null, source: src.base, run: runOrFolder, error: `status ${fileRes.status}` };
                                }
                                const blob = await fileRes.blob();
                                const url = URL.createObjectURL(blob);
                                objectUrls.push(url);
                                return { name, url, source: src.base, run: runOrFolder };
                            } catch (innerEx) {
                                return { name, url: null, source: src.base, run: runOrFolder, error: String(innerEx) };
                            }
                        }));

                        allFetched.push(...fetched.filter(x => x.url));
                    } catch (srcEx) {
                        console.warn(`Failed to fetch from source ${src.base}: ${String(srcEx)}`);
                        continue;
                    }
                }

                if (!cancelled) setImages(allFetched);
            } catch (ex) {
                if (!cancelled) setError(ex?.message ?? String(ex));
            } finally {
                if (!cancelled) setLoading(false);
            }
        }

        loadResults();

        return () => {
            cancelled = true;
            objectUrls.forEach(u => URL.revokeObjectURL(u));
        };
    }, []);

    return (
        <div style={containerStyle}>
            {/* Кнопка завжди є на екрані */}
            <button style={buttonStyle} onClick={onBack}>Назад у меню</button>

            <h3>Аналітика</h3>
            <p>Завантаження графіків з сервера результатів.</p>

            {loading && <div>Завантаження...</div>}
            {error && (
                <div style={{ color: "red" }}>
                    Помилка: {error}
                </div>
            )}

            {!loading && images.length === 0 && !error && (
                <div>Немає зображень для відображення.</div>
            )}

            <div style={imagesGridStyle}>
                {images.map(img => (
                    <div key={`${img.source}|${img.run}|${img.name}`} style={imageCardStyle}>
                        <div style={{ marginBottom: 6, fontSize: 12, color: "#333" }}>{img.name}</div>
                        {img.run && <div style={{ marginBottom: 6, fontSize: 11, color: "#666" }}>Run/Folder: {img.run} — Source: {img.source}</div>}
                        <a href={img.url} target="_blank" rel="noreferrer">
                            <img src={img.url} alt={img.name} style={{ maxWidth: 360, height: "auto", display: "block" }} />
                        </a>
                    </div>
                ))}
            </div>
        </div>
    );
}

export default Analytics;