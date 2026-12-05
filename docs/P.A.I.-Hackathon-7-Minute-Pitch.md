# P.A.I. - 7-Minute Hackathon Pitch
*Let AI buy. Keep humans in control.*
**Speaker: [Name] | Target: 7 minutes | Spoken language: English**

## PRESENTER NOTE - ACCURACY
The current app is running in DEMO mode. In this run, payment capture is simulated and no money moves. Stripe Test Mode code is present, but describe a Stripe PaymentIntent as active only if the app badge says STRIPE TEST MODE and you have verified that live test flow. The visible product and merchant records are synthetic sample data. The AI can rank items returned by the catalog; it is not searching live stores. OBP currently supplies a public bank directory only, not account access or payment initiation.

## 1. OPENING - 0:00 to 0:40
> *[STAGE] Start with the question. Pause for a beat.*
"Would you let an AI agent spend your money? Agents can already choose products and act quickly. But speed without boundaries can mean the wrong product, the wrong seller, or a purchase beyond what the user intended."
"P.A.I. is built around a simple promise: Let AI buy. Keep humans in control."

## 2. THE PROBLEM - 0:40 to 1:25
"The challenge is not simply helping an AI find something to buy. It is deciding what that agent is allowed to do when a payment is about to happen. A sentence in a prompt is not a financial control. The rules must be checked by the payment authorization layer itself."
"That is where cyber risk, payments, and commerce meet. People want the convenience of an agent, without giving it unlimited authority or having to approve every safe action manually."

## 3. THE SOLUTION - 1:25 to 2:25
"P.A.I. stands for Powered by Artificial Intelligence. It sits between an authenticated shopping agent and the payment flow. The user sets a maximum per purchase and, if needed, allowed product categories."
"Search and spending authority are separate. P.A.I. can show matching options at different prices, including options above the agent's limit. The limit is checked when the agent requests the purchase. That way, the user can compare the full range while the backend still blocks an unauthorized payment."
"For each purchase, the server reloads the catalog record and calculates the amount itself. A deterministic Risk Engine explains its decision. The result is APPROVED, NEEDS APPROVAL, or BLOCKED. The AI may help rank catalog matches, but it cannot change the saved policy, the server-side price, or the final decision."

## 4. LIVE DEMO - 2:25 to 4:55
> *[STAGE] Open P.A.I. Search for wireless headphones. Point out the price range and that these are sample catalog records.*
"Here are several headphone options across different price points. These are clearly labeled sample products, so this demo shows the authorization flow rather than live retailer inventory. The agent's maximum is 100 euros."

> *[STAGE] Select PAI Wave ANC at EUR 89.90. Submit the protected purchase request and show the result.*
"This trusted demo seller is below the 100-euro limit. P.A.I. checks the current agent identity, the catalog price, and the risk rules. It is APPROVED."
> *[STAGE] If the badge says DEMO, say: "This run simulates capture locally. No money moves." If the badge says STRIPE TEST MODE, first verify Stripe's test PaymentIntent and then say: "This is a Stripe test transaction; no real money moves."*

> *[STAGE] Return to the results. Select PAI Quiet Travel at EUR 149.00, still visible above the agent's maximum.*
"This option remains visible so the user can compare it. But when the agent requests it, the backend sees that 149 euros exceeds the saved 100-euro ceiling. The result is BLOCKED, and no PaymentIntent is created. The browser and the AI cannot raise that limit."

> *[STAGE] Return to the results. Select PAI Office Focus at EUR 72.00 from the new seller. Open Approval Center and point out its explanation.*
"This purchase is within the limit, but the sample seller is new and unverified. P.A.I. routes it to NEEDS APPROVAL. The user can see the amount, seller, risk reason, and payment status, then approve or reject it."
> *[STAGE] In DEMO mode, call the capture simulated. In Stripe Test Mode, show the PaymentIntent status.*
"Every decision is saved in transaction history, so the owner can audit what the agent requested and how P.A.I. responded."

## 5. HOW IT IS BUILT - 4:55 to 5:45
"The prototype uses FastAPI and SQLite. Agent authentication and spending policy are checked on the server. Purchase requests send a product ID, not a trusted client price. The backend reloads the product and derives the amount. Idempotency helps prevent duplicate payment creation and capture."
"The Stripe PaymentIntent path supports automatic capture for APPROVED and manual capture for NEEDS APPROVAL. In today's DEMO run, that behavior is simulated. A verified Stripe Test Mode run requires a server-side test secret; that secret never belongs in the browser."
"The sample catalog's seller signals are also synthetic. OBP is connected only to its public sandbox bank directory. These limits are explicit, and the core prototype demonstrates the trust boundary and policy decision before payment."

## 6. BUSINESS POTENTIAL - 5:45 to 6:25
"The first customers could be AI-agent platforms, fintechs, and merchants that need a consistent authorization layer before an agent can spend. A transaction-based API or a SaaS offering could be tested with one agent platform and one merchant partner. That is a business hypothesis, not a validated revenue claim."
"The opportunity is to let people grant bounded authority to agents and retain an understandable approval path and an audit trail."

## 7. CLOSE - 6:25 to 7:00
> *[STAGE] Slow down. Return to the tagline.*
"P.A.I. does not ask people to choose between useful automation and financial control. The agent can act within permission. The backend enforces the boundary. And when a decision needs human judgment, the person stays in control."
"P.A.I. - Powered by Artificial Intelligence. Let AI buy. Keep humans in control. Thank you."

## LIKELY JUDGE QUESTIONS

### Are these real retailer listings?
No. They are labeled synthetic sample products and sellers. The prototype demonstrates discovery-to-authorization behavior. A production product search needs retailer or marketplace data integrations.

### Does the AI decide whether a payment is safe?
No. It can rank available catalog products. The server-side policy and deterministic Risk Engine decide whether a payment is approved, needs human approval, or is blocked.

### Is Stripe live in this demo?
Check the badge. DEMO means simulated payment behavior and no money movement. STRIPE TEST MODE means server-side Stripe test credentials are configured and test PaymentIntents are being used. Test Mode still does not move real money.

### Does P.A.I. use OBP to pay from a bank account?
No. The current integration reads the public sandbox bank directory. Account consent and account-level payment initiation are not implemented.

### What would you build next?
Connect a verified merchant catalog, validate live prices and seller identities, then run an end-to-end Stripe Test Mode transaction with a partner agent. Keep payment policy enforced independently of the AI model.

## BEFORE PRESENTING
- Keep the app badge visible and describe the actual payment mode shown.
- Set the agent maximum to EUR 100. Search wireless headphones, then demonstrate Wave ANC (EUR 89.90), Quiet Travel (EUR 149.00), and Office Focus (EUR 72.00).
- Confirm the seller labels and product prices still match before using the named examples.
- Use the Over-limit purchase to show BLOCKED and no PaymentIntent. Use the new-seller purchase to show NEEDS APPROVAL.
- Do not describe sample products or seller signals as real listings or verified merchants.
- To demonstrate Stripe Test Mode, configure a valid STRIPE_SECRET_KEY=sk_test_... only in the server .env, set PAI_PAYMENT_MODE=stripe, and verify a test PaymentIntent before presenting. Never share the secret key in frontend code or slides.
- Rehearse with a timer. If the demo runs long, shorten the business section, not the policy demonstration.
