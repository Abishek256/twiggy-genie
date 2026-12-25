import { useCallback, useEffect, useState } from "react";
import { request } from "./api.js";
import Cart from "./components/Cart.jsx";
import Chat from "./components/Chat.jsx";
import Orders from "./components/Orders.jsx";
import Profile from "./components/Profile.jsx";
import Welcome from "./components/Welcome.jsx";

const KEY = "twiggy-token";
const load = () => {
  try { return localStorage.getItem(KEY); } catch { return null; }
};
const save = (token) => {
  try {
    token ? localStorage.setItem(KEY, token) : localStorage.removeItem(KEY);
  } catch { /* private window: stay signed in for this tab only */ }
};

export default function App() {
  const [token, setToken] = useState(load);
  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState(null);
  const [orders, setOrders] = useState([]);
  const [tab, setTab] = useState("cart");
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");
  const [session, setSession] = useState(0); // bumping this starts a new chat
  const [cartEdits, setCartEdits] = useState(0);

  const signIn = (next) => { save(next); setToken(next); setError(""); };
  const signOut = useCallback(() => {
    save(null);
    setToken(null);
    setProfile(null);
    setCart(null);
    setOrders([]);
  }, []);

  const fail = useCallback(
    (e) => (e.status === 401 ? signOut() : setError(e.message)),
    [signOut],
  );

  /** Cart and orders always come from the backend; nothing is mirrored by hand. */
  const refresh = useCallback(async () => {
    if (!token) return;
    try {
      const [nextCart, nextOrders] = await Promise.all([
        request("/api/cart", { token }),
        request("/api/orders", { token }),
      ]);
      setCart(nextCart);
      setOrders(nextOrders);
      setError("");
    } catch (e) {
      fail(e);
    }
  }, [token, fail]);

  useEffect(() => {
    if (!token) return;
    request("/api/profile", { token }).then(setProfile).catch(fail);
    refresh();
  }, [token, fail, refresh]);

  const active = orders.some((o) => !["DELIVERED", "CANCELLED"].includes(o.status));
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(refresh, 4000);
    return () => clearInterval(timer);
  }, [active, refresh]);

  async function changeCart(method, path, body) {
    try {
      setCart(await request(path, { token, method, body }));
      setCartEdits((n) => n + 1);
      setError("");
    } catch (e) {
      fail(e);
    }
  }

  if (!token) return <Welcome onSignIn={signIn} />;

  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) || 0;
  return (
    <div className="app">
      <header>
        <div className="brand">🧞 Twiggy <span>Genie</span></div>
        {profile && (
          <button className="chip" onClick={() => setEditing(true)}>
            {profile.city} · {profile.diet}
            {profile.allergens.length > 0 && ` · no ${profile.allergens.join(", ")}`}
            <b> Edit</b>
          </button>
        )}
        <div className="spacer" />
        <button className="ghost" onClick={() => setSession((n) => n + 1)}>New chat</button>
        <button className="ghost" onClick={signOut}>Sign out</button>
      </header>

      {error && <div className="banner" role="alert">{error}</div>}

      <main>
        <Chat
          key={`${token}-${session}`}
          token={token}
          cartEdits={cartEdits}
          onChanged={refresh}
          onAdd={(dish) => changeCart("POST", "/api/cart/items", { dish_id: dish.id })}
          onOrdered={() => setTab("orders")}
        />
        <aside>
          <nav>
            <button className={tab === "cart" ? "on" : ""} onClick={() => setTab("cart")}>
              Cart {count > 0 && <em>{count}</em>}
            </button>
            <button className={tab === "orders" ? "on" : ""} onClick={() => setTab("orders")}>
              Orders {orders.length > 0 && <em>{orders.length}</em>}
            </button>
          </nav>
          {tab === "cart" ? (
            <Cart cart={cart} onChange={changeCart} />
          ) : (
            <Orders orders={orders} token={token} onChanged={refresh} onError={fail} />
          )}
        </aside>
      </main>

      {editing && profile && (
        <Profile
          token={token}
          profile={profile}
          onClose={() => setEditing(false)}
          onSaved={(next) => {
            setProfile(next);
            setEditing(false);
            setSession((n) => n + 1); // old suggestions may no longer be safe
            refresh();
          }}
        />
      )}
    </div>
  );
}
