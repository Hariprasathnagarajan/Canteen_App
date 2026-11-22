import { memo } from 'react';

/**
 * Standard Indian Cafeteria FSSAI Veg / Non-Veg Indicator
 * Green square with circle = Veg (bg-emerald-50 text-emerald-700 border-emerald-300)
 * Red/Brown square with triangle = Non-Veg (bg-rose-50 text-rose-700 border-rose-300)
 */
const VegBadge = memo(function VegBadge({ isVeg = true, size = 'sm', showLabel = false, className = '' }) {
  const isVegetarian = Boolean(isVeg);

  const sizeClasses = {
    xs: {
      box: 'h-3.5 w-3.5 p-0.5 rounded-[3px]',
      dot: 'h-1.5 w-1.5',
      triangle: 'border-l-[3px] border-r-[3px] border-b-[5px]',
      badge: 'px-1.5 py-0.5 text-[9px]',
    },
    sm: {
      box: 'h-4 w-4 p-0.5 rounded-[4px]',
      dot: 'h-1.5 w-1.5',
      triangle: 'border-l-[3.5px] border-r-[3.5px] border-b-[6px]',
      badge: 'px-2 py-0.5 text-[10px]',
    },
    md: {
      box: 'h-5 w-5 p-0.5 rounded-[5px]',
      dot: 'h-2 w-2',
      triangle: 'border-l-[4px] border-r-[4px] border-b-[7px]',
      badge: 'px-2.5 py-1 text-xs',
    },
  }[size] || {
    box: 'h-4 w-4 p-0.5 rounded-[4px]',
    dot: 'h-1.5 w-1.5',
    triangle: 'border-l-[3.5px] border-r-[3.5px] border-b-[6px]',
    badge: 'px-2 py-0.5 text-[10px]',
  };

  if (showLabel) {
    return (
      <span
        className={`inline-flex items-center gap-1.5 rounded-md border font-bold uppercase tracking-wider ${
          isVegetarian
            ? 'bg-emerald-50 text-emerald-700 border-emerald-300'
            : 'bg-rose-50 text-rose-700 border-rose-300'
        } ${sizeClasses.badge} ${className}`}
        title={isVegetarian ? 'Vegetarian' : 'Non-Vegetarian'}
        aria-label={isVegetarian ? 'Vegetarian dish' : 'Non-Vegetarian dish'}
      >
        <span
          className={`flex items-center justify-center border-2 bg-white ${
            isVegetarian ? 'border-emerald-600' : 'border-rose-600'
          } ${sizeClasses.box}`}
        >
          {isVegetarian ? (
            <span className={`rounded-full bg-emerald-600 ${sizeClasses.dot}`} />
          ) : (
            <span
              className={`w-0 h-0 border-l-transparent border-r-transparent border-b-rose-600 ${sizeClasses.triangle}`}
            />
          )}
        </span>
        <span>{isVegetarian ? 'Veg' : 'Non-Veg'}</span>
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 shrink-0 ${className}`}
      title={isVegetarian ? 'Vegetarian' : 'Non-Vegetarian'}
      aria-label={isVegetarian ? 'Vegetarian dish' : 'Non-Vegetarian dish'}
    >
      <span
        className={`flex items-center justify-center border-2 bg-white ${
          isVegetarian ? 'border-emerald-600' : 'border-rose-600'
        } ${sizeClasses.box}`}
      >
        {isVegetarian ? (
          <span className={`rounded-full bg-emerald-600 ${sizeClasses.dot}`} />
        ) : (
          <span
            className={`w-0 h-0 border-l-transparent border-r-transparent border-b-rose-600 ${sizeClasses.triangle}`}
          />
        )}
      </span>
    </span>
  );
});

export default VegBadge;
