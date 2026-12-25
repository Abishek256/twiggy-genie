export default function Confirmation({ pending, onConfirm, onDecline }) {
  const p = pending.preview;
  return (
    <div className="card confirm">
      <h3>{pending.second_approval ? "Second approval needed" : "Review your order"}</h3>
      <div className="muted">{p.restaurant.name} · about {p.eta_minutes} min</div>
      <table>
        <tbody>
          {p.items.map((i) => (
            <tr key={i.dish_id}>
              <td>{i.quantity} × {i.name}<small>₹{i.unit_price} each</small></td>
              <td>₹{i.subtotal}</td>
            </tr>
          ))}
          <tr><td>Delivery fee</td><td>₹{p.delivery_fee}</td></tr>
          <tr className="total"><td>Total</td><td>₹{pending.total}</td></tr>
        </tbody>
      </table>
      <div className="muted">Deliver to {p.delivery_address || `your location in ${p.delivery_city}`}</div>
      {pending.second_approval && (
        <div className="note">Nothing is ordered yet. This is a large order, so confirm ₹{pending.total} again.</div>
      )}
      <small>{p.allergen_note}</small>
      {p.warnings.map((w) => <div className="note" key={w.code + w.dish_id}>{w.message}</div>)}
      <div className="row end">
        <button className="ghost" onClick={onDecline}>Not now</button>
        <button className="primary" onClick={onConfirm}>Confirm ₹{pending.total}</button>
      </div>
    </div>
  );
}
