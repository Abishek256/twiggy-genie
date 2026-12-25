import { useState } from "react";
import { request } from "../api.js";
import ProfileFields from "./ProfileFields.jsx";

const MODES = [["guest", "Quick start"], ["login", "Log in"], ["register", "Create account"]];

export default function Welcome({ onSignIn }) {
  const [mode, setMode] = useState("guest");
  const [account, setAccount] = useState({ name: "", email: "", password: "", address: "" });
  const [prefs, setPrefs] = useState({ city: "Bengaluru", diet: "veg", allergens: [], budget: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const budget = prefs.budget ? Number(prefs.budget) : null;
    const { city, diet, allergens } = prefs;
    const calls = {
      guest: ["/api/eval/token", { city, diet, allergens, budget }],
      login: ["/api/auth/login", { email: account.email, password: account.password }],
      register: ["/api/auth/register",
        { ...account, address: account.address || null, city, diet, allergens,
          default_budget: budget }],
    };
    const [path, body] = calls[mode];
    try {
      onSignIn((await request(path, { method: "POST", body })).token);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  const field = (key, label, type = "text", extra = {}) => (
    <label>
      {label}
      <input type={type} value={account[key]} required={key !== "address"} {...extra}
             onChange={(e) => setAccount({ ...account, [key]: e.target.value })} />
    </label>
  );

  return (
    <div className="welcome">
      <form className="card" onSubmit={submit}>
        <div className="brand big">🧞 Twiggy <span>Genie</span></div>
        <p className="muted">Tell Genie what you crave. It finds it, and orders only when you say yes.</p>
        <nav>
          {MODES.map(([key, label]) => (
            <button type="button" key={key} className={mode === key ? "on" : ""}
                    onClick={() => { setMode(key); setError(""); }}>
              {label}
            </button>
          ))}
        </nav>
        {mode === "register" && field("name", "Name")}
        {mode !== "guest" && field("email", "Email", "email")}
        {mode !== "guest" && field("password", "Password", "password",
          mode === "register" ? { minLength: 8 } : {})}
        {mode === "register" && field("address", "Delivery address (optional)")}
        {mode !== "login" && <ProfileFields value={prefs} onChange={setPrefs} />}
        {error && <div className="banner" role="alert">{error}</div>}
        <button className="primary" disabled={busy}>
          {busy ? "One moment…" : mode === "login" ? "Log in" : "Start ordering"}
        </button>
      </form>
    </div>
  );
}
