import { useEffect, useRef, useState } from "react";
import { streamChat } from "../api.js";
import Confirmation from "./Confirmation.jsx";

const EXAMPLES = [
  "Something spicy under ₹300 that arrives in 30 minutes",
  "A vegetarian dinner under ₹350 without dairy",
  "A dosa under ₹400",
];
const LABELS = {
  search_restaurants: "Searching restaurants", get_menu: "Reading the menu",
  add_to_cart: "Updating your cart", view_cart: "Checking your cart",
  preview_order: "Preparing the order preview", place_order: "Placing your order",
  track_order: "Tracking your order", cancel_order: "Cancelling the order",
};

/** Renders **bold** without ever injecting HTML. */
function RichText({ text }) {
  return text.split("**").map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}

function Trace({ steps }) {
  return (
    <ul className="trace">
      {steps.map((s, i) => (
        <li key={i} className={s.running ? "running" : s.ok ? "ok" : "failed"}>
          <span>{s.running ? "…" : s.ok ? "✓" : "!"}</span>
          {LABELS[s.tool] || s.tool}
          <code>{s.tool}</code>
          {!s.running && !s.ok && <small>{s.error?.replaceAll("_", " ").toLowerCase()}</small>}
        </li>
      ))}
    </ul>
  );
}

export default function Chat({ token, cartEdits, onChanged, onAdd, onOrdered }) {
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null);
  const conversation = useRef(null);
  const end = useRef(null);

  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy, pending]);
  // Editing the cart outside the chat voids the preview on screen.
  useEffect(() => { setPending(null); }, [cartEdits]);

  async function send(text, approve) {
    if (!text.trim() || busy) return;
    setBusy(true);
    setDraft("");
    setPending(null);
    setMessages((m) => [...m, { from: "user", text }, { from: "genie", text: "", steps: [] }]);
    const update = (change) =>
      setMessages((m) => [...m.slice(0, -1), { ...m.at(-1), ...change(m.at(-1)) }]);
    try {
      await streamChat(token, {
        message: text, conversation_id: conversation.current,
        approve_confirmation_id: approve || null,
      }, (event) => {
        if (event.type === "tool_start") {
          update((last) => ({ steps: [...last.steps, { tool: event.tool, running: true }] }));
        } else if (event.type === "tool_end") {
          update((last) => {
            const steps = [...last.steps];
            const i = steps.findLastIndex((s) => s.running && s.tool === event.tool);
            steps[i < 0 ? steps.length : i] = event;
            return { steps };
          });
          if (["add_to_cart", "place_order", "cancel_order"].includes(event.tool)) onChanged();
        } else if (event.type === "final") {
          conversation.current = event.conversation_id;
          update(() => ({ text: event.reply, suggestions: event.suggestions }));
          setPending(event.pending);
          onChanged();
          if (event.order) onOrdered();
        } else {
          update(() => ({ text: event.message, failed: true }));
        }
      });
    } catch (e) {
      update(() => ({ text: e.message, failed: true }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="chat">
      <div className="scroll">
        {messages.length === 0 && (
          <div className="empty">
            <h1>What are you craving?</h1>
            <p className="muted">Your diet and allergies are applied to every search.</p>
            {EXAMPLES.map((e) => <button key={e} className="pill" onClick={() => send(e)}>{e}</button>)}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.from} ${m.failed ? "failed" : ""}`}>
            {m.steps?.length > 0 && <Trace steps={m.steps} />}
            {/* The card below repeats the preview text, so show it once. */}
            {m.text && (
              <div className="bubble">
                {pending?.preview && !busy && i === messages.length - 1
                  ? "Check the order below, then press Confirm or type yes."
                  : <RichText text={m.text} />}
              </div>
            )}
            {m.from === "genie" && !m.text && <div className="bubble typing"><i /><i /><i /></div>}
            {m.suggestions?.length > 0 && (
              <div className="dishes">
                {m.suggestions.map((d) => (
                  <article key={d.id}>
                    <strong>{d.name}</strong>
                    <span className="muted">{d.restaurant_name} · ★ {d.restaurant_rating}</span>
                    <span className="muted">
                      {d.eta_minutes} min{d.spice_level >= 3 && " · 🌶 spicy"}
                      {d.allergens.length > 0 && ` · has ${d.allergens.join(", ")}`}
                    </span>
                    <div className="row between">
                      <b>₹{d.price}</b>
                      <button className="ghost" onClick={() => onAdd(d)}>Add</button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </div>
        ))}
        {pending?.preview && !busy && (
          <Confirmation
            pending={pending}
            onConfirm={() => send(`Confirm order of ₹${pending.total}`, pending.id)}
            onDecline={() => send("no")}
          />
        )}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(draft); }}>
        <input value={draft} maxLength={2000} aria-label="Message Genie"
               placeholder="Ask for food, change your cart, track an order…"
               onChange={(e) => setDraft(e.target.value)} />
        <button className="primary" disabled={busy || !draft.trim()}>Send</button>
      </form>
    </section>
  );
}
