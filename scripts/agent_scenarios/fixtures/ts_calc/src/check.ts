import { subtotal, withTax } from "./calc";

const items = [
  { name: "pen", priceCents: 150, quantity: 2 },
  { name: "book", priceCents: "1200", quantity: 1 },
];
const total = withTax(subtotal(items), 0.1);
if (total !== 1650) {
  console.error("expected 1650, got " + total);
  process.exit(1);
}
console.log("ok " + total);
