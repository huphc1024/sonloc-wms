export const ROUTE_POINT_LIMIT = 25;

export function moveRoutePoint(points, index, delta) {
  const target = index + delta;
  if (target < 0 || target >= points.length) return points;
  const next = points.slice();
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}
