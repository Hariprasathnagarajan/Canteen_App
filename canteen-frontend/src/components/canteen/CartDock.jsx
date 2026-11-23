import { memo, useEffect, useId, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowRight,
  ChevronDown,
  Loader2,
  LockKeyhole,
  Minus,
  Plus,
  ShoppingBag,
  Trash2,
  TriangleAlert,
} from 'lucide-react';

const CartDock = memo(function CartDock({
  items = [],
  count,
  total,
  balance,
  placing,
  insufficient,
  hasUnavailableItems = false,
  canOrder = true,
  onOrder,
  onDenied,
  onIncrement,
  onDecrement,
  onRemove,
}) {
  const blocked = !canOrder;
  const panelId = useId();
  const [expanded, setExpanded] = useState(true);

  useEffect(() => {
    if (count > 0) setExpanded(true);
  }, [count]);

  const canConfirm = !blocked && !placing && !insufficient && !hasUnavailableItems && count > 0;
  const confirmLabel = blocked ? 'Order Locked' : placing ? 'Placing…' : 'Confirm Order';
  const confirmAriaLabel = blocked
    ? 'Ordering is not permitted for this role'
    : `Confirm order for ${count} items totaling ${total} tokens`;

  return (
    <AnimatePresence>
      {(count > 0 || blocked) && (
        <motion.div
          role="region"
          aria-label="Canteen Order Cart Dock"
          initial={{ opacity: 0, y: 30, scale: 0.96 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 30, scale: 0.96 }}
          transition={{ type: 'spring', stiffness: 320, damping: 26 }}
          className="fixed bottom-[calc(4.2rem+env(safe-area-inset-bottom,0px))] lg:bottom-4 z-50 w-[calc(100%-1rem)] lg:left-1/2 lg:-translate-x-1/2 max-w-md"
        >
          <div className="glass-dock rounded-2xl p-2.5 text-white border border-white/20 shadow-xl backdrop-blur-md">
            <div className="flex items-center gap-2.5 px-0.5">
              <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${blocked ? 'bg-slate-600' : 'bg-cobalt-600 shadow-cobalt'}`}>
                {!blocked && placing ? (
                  <Loader2 className="h-4 w-4 animate-spin text-white" strokeWidth={2} aria-hidden="true" />
                ) : blocked ? (
                  <LockKeyhole className="h-4 w-4 text-white" strokeWidth={2} aria-hidden="true" />
                ) : (
                  <ShoppingBag className="h-4 w-4 text-white" strokeWidth={2} aria-hidden="true" />
                )}
              </div>

              <div className="min-w-0 flex-1 leading-tight">
                <p className="font-mono-tokens text-[10px] uppercase tracking-wider text-slate-300 font-semibold">
                  {count} item{count === 1 ? '' : 's'} selected
                </p>
                <p className="font-mono-tokens text-sm font-extrabold text-white">
                  {total} <span className="text-[11px] font-semibold text-slate-300">tk</span>
                  {!blocked && (
                    <span className="ml-2 text-[10px] font-semibold text-slate-300">
                      Balance {balance} tk
                    </span>
                  )}
                </p>
              </div>

              {count > 0 && !blocked && (
                <button
                  type="button"
                  onClick={() => setExpanded((v) => !v)}
                  aria-expanded={expanded}
                  aria-controls={panelId}
                  aria-label={expanded ? 'Hide selected items' : 'Review selected items'}
                  className="btn-tactile inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-white/15 bg-white/10 text-white hover:bg-white/15"
                >
                  <ChevronDown
                    className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`}
                    strokeWidth={2.2}
                    aria-hidden="true"
                  />
                </button>
              )}

              <button
                type="button"
                onClick={blocked ? onDenied : onOrder}
                disabled={!blocked && !canConfirm}
                aria-disabled={blocked}
                aria-label={confirmAriaLabel}
                className={`btn-tactile inline-flex shrink-0 items-center gap-1 rounded-xl px-3.5 py-2 text-xs font-bold shadow-cobalt transition-colors ${
                  blocked
                    ? 'cursor-not-allowed bg-slate-600 text-slate-200 opacity-70'
                    : 'bg-cobalt-600 text-white hover:bg-cobalt-500 disabled:cursor-not-allowed disabled:opacity-50'
                }`}
              >
                {confirmLabel}
                {!blocked && !placing && <ArrowRight className="h-3.5 w-3.5" strokeWidth={2.4} aria-hidden="true" />}
              </button>
            </div>

            <AnimatePresence initial={false}>
              {expanded && count > 0 && !blocked && (
                <motion.div
                  id={panelId}
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: 'auto', opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.2, ease: 'easeOut' }}
                  className="overflow-hidden"
                >
                  <div className="mt-2.5 border-t border-white/10 pt-2.5">
                    <div className="mb-2 flex items-center justify-between px-0.5">
                      <p className="text-[11px] font-bold uppercase tracking-wider text-slate-300">Selected Items</p>
                      <p className="font-mono-tokens text-[11px] font-semibold text-slate-300">{total} tk total</p>
                    </div>

                    <ul className="max-h-[34dvh] space-y-1.5 overflow-y-auto pr-0.5 overscroll-contain">
                      {items.map((cartItem) => {
                        const item = cartItem.item || {};
                        const name = item.name || 'Item';
                        const unitPrice = Number(cartItem.price ?? item.price ?? 0);
                        const qty = Number(cartItem.quantity || 0);
                        const lineTotal = unitPrice * qty;
                        const unavailable = Boolean(cartItem.unavailable || item.is_available === false);

                        return (
                          <li
                            key={cartItem.menu_item_id}
                            className="rounded-xl border border-white/10 bg-white/6 px-2.5 py-2"
                          >
                            <div className="flex items-start gap-2">
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <p className="truncate text-xs font-semibold text-white" title={name}>{name}</p>
                                  {unavailable && (
                                    <span className="inline-flex items-center rounded-md border border-amber-300/40 bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-200">
                                      Unavailable
                                    </span>
                                  )}
                                </div>
                                <p className="mt-0.5 font-mono-tokens text-[10px] text-slate-300">
                                  {unitPrice} tk each
                                </p>
                              </div>

                              <div className="flex items-center gap-1 rounded-lg border border-white/10 bg-slate-950/20 p-0.5">
                                <button
                                  type="button"
                                  onClick={() => onDecrement(cartItem.menu_item_id)}
                                  aria-label={`Decrease quantity of ${name}`}
                                  className="btn-tactile inline-flex h-7 w-7 items-center justify-center rounded-md bg-white/10 text-white hover:bg-white/20"
                                >
                                  <Minus className="h-3.5 w-3.5" strokeWidth={2.4} aria-hidden="true" />
                                </button>
                                <span className="min-w-[1.5rem] text-center font-mono-tokens text-xs font-bold text-white" aria-label={`${name} quantity ${qty}`}>
                                  {qty}
                                </span>
                                <button
                                  type="button"
                                  onClick={() => onIncrement(cartItem.menu_item_id)}
                                  disabled={unavailable}
                                  aria-label={`Increase quantity of ${name}`}
                                  className="btn-tactile inline-flex h-7 w-7 items-center justify-center rounded-md bg-cobalt-500 text-white hover:bg-cobalt-400 disabled:cursor-not-allowed disabled:opacity-45"
                                >
                                  <Plus className="h-3.5 w-3.5" strokeWidth={2.4} aria-hidden="true" />
                                </button>
                              </div>

                              <div className="flex shrink-0 flex-col items-end gap-1">
                                <span className="font-mono-tokens text-xs font-bold text-cobalt-100">{lineTotal} tk</span>
                                <button
                                  type="button"
                                  onClick={() => onRemove(cartItem.menu_item_id)}
                                  aria-label={`Remove ${name} from cart`}
                                  className="btn-tactile inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-300 hover:bg-red-500/15 hover:text-red-200"
                                >
                                  <Trash2 className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
                                </button>
                              </div>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            {blocked && (
              <div className="mt-2 flex items-center gap-1 text-[10px] font-bold text-amber-200 bg-amber-950/60 px-2 py-1 rounded-lg border border-amber-500/40">
                <TriangleAlert className="h-3 w-3 shrink-0" strokeWidth={2} aria-hidden="true" /> 403 — only diner accounts can place orders
              </div>
            )}

            {hasUnavailableItems && !blocked && (
              <div className="mt-2 flex items-center gap-1 text-[10px] font-bold text-amber-200 bg-amber-950/60 px-2 py-1 rounded-lg border border-amber-500/40">
                <TriangleAlert className="h-3 w-3 shrink-0" strokeWidth={2} aria-hidden="true" /> Remove unavailable items to continue
              </div>
            )}

            {insufficient && !blocked && (
              <div className="mt-2 flex items-center gap-1 text-[10px] font-bold text-red-300 bg-red-950/60 px-2 py-1 rounded-lg border border-red-500/40">
                <TriangleAlert className="h-3 w-3 shrink-0" strokeWidth={2} aria-hidden="true" /> Insufficient tokens ({balance} tk available)
              </div>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
});

export default CartDock;
