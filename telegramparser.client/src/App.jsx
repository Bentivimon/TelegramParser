import LoginForm from "./components/LoginForm";

function App() {
    return (
        <div
            style={{
                display: "grid",
                placeItems: "center",
                height: "100vh",
                margin: 0,
                textAlign: "center",
            }}
        >
            <div>
                <LoginForm />
            </div>
        </div>
    );
}

export default App;
