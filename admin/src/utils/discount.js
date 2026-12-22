export function percentageToBps(value) {
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(value)) return null;
  const [integer, fraction = ''] = value.split('.');
  const rate = Number(integer) * 100 + Number(fraction.padEnd(2, '0'));
  return rate <= 10000 ? rate : null;
}

export function discountVnd(gross, rate) {
  return Number((BigInt(gross) * BigInt(rate) + 5000n) / 10000n);
}
