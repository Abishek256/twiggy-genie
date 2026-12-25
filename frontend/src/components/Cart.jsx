export default function Cart({ cart, onChange }) {
  if (!cart?.items.length)
    return <div className="panel muted">Your cart is empty. Ask Genie for something tasty.</div>;
  const setQuantity = (item, quantity) =>
    onChange("POST", "/api/cart/items", { dish_id: item.dish_id, quantity, mode: "set" });
  return (
    <div className="panel">
      <h3>{cart.restaurant.name}</h3>
      {cart.eta_minutes && <div className="muted">About {cart.eta_minutes} min</div>}
      {cart.items.map((item) => (
        <div className="line" key={item.dish_id}>
          <div>
            <strong>{item.name}</strong>
            <small>₹{item.unit_price} each</small>
          </div>
          <div className="stepper">
            <button aria-label={`Remove one ${item.name}`}
                    onClick={() => setQuantity(item, item.quantity - 1)}>−</button>
            <span>{item.quantity}</span>
            <button aria-label={`Add one ${item.name}`}
                    onClick={() => setQuantity(item, item.quantity + 1)}>+</button>
          </div>
          <b>₹{item.subtotal}</b>
        </div>
      ))}
      <dl>
        <dt>Subtotal</dt><dd>₹{cart.subtotal}</dd>
        <dt>Delivery fee</dt><dd>₹{cart.delivery_fee}</dd>
        <dt className="total">Total</dt><dd className="total">₹{cart.total}</dd>
      </dl>
      {cart.problems.map((p) => <div className="banner" key={p.code + p.dish_id}>{p.message}</div>)}
      {cart.warnings.map((w) => <div className="note" key={w.code + w.dish_id}>{w.message}</div>)}
      <p className="muted small">{cart.allergen_note}</p>
      <p className="muted small">To order, ask Genie to “show my order preview”.</p>
      <button className="ghost" onClick={() => onChange("DELETE", "/api/cart")}>Clear cart</button>
    </div>
  );
}
