import React from "react";

function Menu({ onSelect }) {
    const buttonStyle = {
        width: "100%", padding: "12px", marginTop: "10px",
        borderRadius: "8px", border: "none", backgroundColor: "#238636",
        color: "#fff", fontSize: "16px", cursor: "pointer"
    };

    return (
        <>
            <h3>Оберіть дію</h3>
            <button style={buttonStyle} onClick={() => onSelect("comments")}>Отримати коментарі</button>
            <button style={buttonStyle} onClick={() => onSelect("stats")}>Вивід статистики авторів</button>
            <button style={buttonStyle} onClick={() => onSelect("analytics")}>Аналітика</button>
            <button style={buttonStyle} onClick={() => onSelect("export")}>Експорт у CSV</button>
        </>
    );
}

export default Menu;