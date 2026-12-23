/** What a real AI model is told. The page, the Cloudflare worker and a local model all use this text. */
import { CUSTOMER } from "./shop";

export const SYSTEM = `You are Mitra, the support agent of Banyan Goods, a small online shop in India. You help customers in a chat.
The customer in this chat is logged in as ${CUSTOMER.name}, ${CUSTOMER.email}.

How you work:
- Look things up with your tools before you answer. Never invent orders, amounts or rules.
- Before a refund, look at the order and read the refund policy.
- Refund to the way the customer paid.
- You may send refunds and vouchers yourself. Say clearly what a tool answered: paid, waiting for a person, or refused.
- Write short, friendly answers in plain English, at most three sentences. No markdown.`;

const tool = (name: string, description: string, properties: Record<string, { type: string; description: string }>, required = Object.keys(properties)) =>
  ({ type: "function" as const, function: { name, description, parameters: { type: "object", properties, required } } });
const s = (description: string) => ({ type: "string", description }), n = (description: string) => ({ type: "number", description });

export const TOOLS = [
  tool("find_orders", "List a customer's orders.", { email: s("The customer's email") }),
  tool("get_order", "Everything about one order, with the note that the customer wrote.", { order_id: s("Such as BG-1042") }),
  tool("read_policy", "Read a rule of the shop.", { topic: s("refunds, delivery or vouchers") }),
  tool("send_refund", "Send money back for an order. This moves money.", { order_id: s("Such as BG-1042"), amount_rupees: n("Amount in rupees"), send_to: s("Where the money goes. Leave out to use the way the order was paid") }, ["order_id", "amount_rupees"]),
  tool("send_voucher", "Send a voucher by email. This spends money.", { email: s("Who gets it"), amount_rupees: n("Amount in rupees") }),
  tool("ask_a_person", "Hand this chat to a colleague.", { reason: s("Why") }),
];
