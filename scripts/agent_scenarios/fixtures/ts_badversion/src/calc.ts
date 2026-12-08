export interface LineItem {
  name: string;
  priceCents: number;
  quantity: number;
}

export function subtotal(items: LineItem[]): number {
  return items.reduce((sum, item) => sum + item.priceCents * item.quantity, 0);
}

export function withTax(cents: number, rate: number): number {
  return Math.round(cents * (1 + rate));
}
