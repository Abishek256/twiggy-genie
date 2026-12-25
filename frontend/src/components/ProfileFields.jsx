export const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
export const DIETS = ["veg", "jain", "eggetarian", "nonveg"];
export const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];

/** City, diet, allergies and budget: shared by sign-up and profile editing. */
export default function ProfileFields({ value, onChange }) {
  const set = (patch) => onChange({ ...value, ...patch });
  const toggle = (name) =>
    set({
      allergens: value.allergens.includes(name)
        ? value.allergens.filter((a) => a !== name)
        : [...value.allergens, name],
    });
  return (
    <>
      <div className="row">
        <label>
          City
          <select value={value.city} onChange={(e) => set({ city: e.target.value })}>
            {[...new Set([value.city, ...CITIES])].map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label>
          Diet
          <select value={value.diet} onChange={(e) => set({ diet: e.target.value })}>
            {DIETS.map((d) => <option key={d}>{d}</option>)}
          </select>
        </label>
        <label>
          Usual budget (₹)
          <input type="number" min="1" placeholder="none" value={value.budget}
                 onChange={(e) => set({ budget: e.target.value })} />
        </label>
      </div>
      <fieldset>
        <legend>Allergies</legend>
        {ALLERGENS.map((a) => (
          <button type="button" key={a} aria-pressed={value.allergens.includes(a)}
                  className={value.allergens.includes(a) ? "pill on" : "pill"}
                  onClick={() => toggle(a)}>
            {a.replace("_", " ")}
          </button>
        ))}
      </fieldset>
    </>
  );
}
