import { request } from "../api.js";

const FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const nice = (s) => s.replaceAll("_", " ").toLowerCase();
const time = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export default function Orders({ orders, token, onChanged, onError }) {
  if (!orders.length) return <div className="panel muted">No orders yet.</div>;

  async function cancel(order) {
    if (!window.confirm(`Cancel order ${order.order_id}?`)) return;
    try {
      await request(`/api/orders/${order.order_id}/cancel`, { token, method: "POST" });
    } catch (e) {
      onError(e);
    }
    onChanged();
  }

  return (
    <div className="panel">
      {orders.map((o) => (
        <article className="order" key={o.order_id}>
          <div className="row between">
            <strong>{o.restaurant_name}</strong>
            <span className={`status ${o.status}`}>{nice(o.status)}</span>
          </div>
          <small className="muted">{o.order_id}</small>
          {o.items.map((i) => <div key={i.dish_id}>{i.quantity} × {i.name}</div>)}
          <div className="row between">
            <b>₹{o.total}</b>
            {!["DELIVERED", "CANCELLED"].includes(o.status) && (
              <span className="muted">Due about {time(o.estimated_delivery_at)}</span>
            )}
          </div>
          {o.status !== "CANCELLED" && (
            <div className="progress">
              {FLOW.map((step, i) => <i key={step} className={i <= FLOW.indexOf(o.status) ? "on" : ""} />)}
            </div>
          )}
          <ol className="history">
            {o.history.map((h) => <li key={h.status}>{nice(h.status)} <span>{time(h.at)}</span></li>)}
          </ol>
          {o.can_cancel && <button className="ghost" onClick={() => cancel(o)}>Cancel order</button>}
        </article>
      ))}
    </div>
  );
}
