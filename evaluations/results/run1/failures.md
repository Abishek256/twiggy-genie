# Failure analysis

## 36 — FAIL

- **Request:** chicken biryani for two
- **Profile:** {"diet": "nonveg", "allergens": [], "city": "Chennai"}
- **Expected:** {"confirm_before_order": true}
- **Literal request fillable:** True
- **Why it failed:** Quantity is below 2.
- **Conversation:**
  - user: chicken biryani for two
    agent: 'Order preview from Grill Darbar 108:\n- 1 x Hyderabadi Chicken Biryani (Large) @ ₹228 = ₹228\nSubtotal ₹228 + delivery ₹30 = **Total ₹258**\nDeliver to your location in Chennai, in about 30 minutes.\nAllergen data lists declared ingredients only. It has no cross-contamination information.\nReply **yes** to place this order. This preview expires in 10 minutes.'
- **Tool calls:** search_restaurants({"dish_query": "chicken biryani", "cuisine": "Biryani"}) → ok; add_to_cart({"quantity": 1, "dish_id": "D2697", "mode": "add"}) → ok; preview_order({}) → ok
- **Proposed correction:** _to be filled in after review_

## 39 — FAIL

- **Request:** make it two
- **Profile:** {"diet": "veg", "allergens": [], "city": "Delhi"}
- **Expected:** {"asks_clarifying_question": true}
- **Literal request fillable:** True
- **Why it failed:** The reply asks no question.
- **Conversation:**
  - user: make it two
    agent: 'Please tell me what dish or items you would like to order two of!'
- **Tool calls:** none
- **Proposed correction:** _to be filled in after review_

