import { useState } from "react";
import { request } from "../api.js";
import ProfileFields from "./ProfileFields.jsx";

export default function Profile({ token, profile, onSaved, onClose }) {
  const [name, setName] = useState(profile.name);
  const [address, setAddress] = useState(profile.address || "");
  const [prefs, setPrefs] = useState({
    city: profile.city, diet: profile.diet, allergens: profile.allergens,
    budget: profile.default_budget || "",
  });
  const [error, setError] = useState("");

  async function save(event) {
    event.preventDefault();
    const { budget, ...rest } = prefs;
    try {
      onSaved(await request("/api/profile", {
        token, method: "PATCH",
        body: { ...rest, name, address: address || null,
                default_budget: budget ? Number(budget) : null },
      }));
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <div className="modal" onClick={onClose}>
      <form className="card" onClick={(e) => e.stopPropagation()} onSubmit={save}>
        <h2>Your profile</h2>
        <label>Name<input value={name} required onChange={(e) => setName(e.target.value)} /></label>
        <label>Delivery address<input value={address} onChange={(e) => setAddress(e.target.value)} /></label>
        <ProfileFields value={prefs} onChange={setPrefs} />
        {error && <div className="banner" role="alert">{error}</div>}
        <div className="row end">
          <button type="button" className="ghost" onClick={onClose}>Cancel</button>
          <button className="primary">Save</button>
        </div>
      </form>
    </div>
  );
}
