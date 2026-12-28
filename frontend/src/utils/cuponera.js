/**
 * Cómo se enseña una reserva con cuponera: lo que cubren los pases va en ceros.
 * Solo es para mostrar; los montos guardados no cambian (recepción los usa para
 * canjear los pases).
 */
export function sinCuponera(r) {
  const cubierto = Number(r?.cubierto_cuponera || 0);
  if (!r || cubierto <= 0) return r;
  const cubre = new Set(r.jugadores_cuponera || []);
  const total = Math.max(Number(r.total) - cubierto, 0);
  const pagado = Number(r.pagado_dinero || 0);
  return {
    ...r,
    players: (r.players || []).map((p) =>
      cubre.has(p.id) ? { ...p, rate_applied: 0, pga_discount_applied: 0, final_rate: 0 } : p,
    ),
    payments: (r.payments || []).map((p) =>
      p.method === 'CUPONERA' ? { ...p, amount: 0, amount_mxn: 0 } : p,
    ),
    subtotal_green_fees: Math.max(Number(r.subtotal_green_fees) - cubierto, 0),
    discount_amount: total ? r.discount_amount : 0,
    pga_discount_amount: total ? r.pga_discount_amount : 0,
    total,
    total_paid: pagado,
    balance: Math.max(total - pagado, 0),
  };
}
