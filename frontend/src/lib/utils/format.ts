/**
 * Formats a number as USD, e.g. 1234.5 -> "$1234.50".
 * Accepts strings too since some API fields (e.g. order totals) are
 * serialized as strings to preserve decimal precision.
 */
export function formatCurrency(value: number | string): string {
  return `$${Number(value).toFixed(2)}`
}

/** First character of a name, used for the round avatar placeholders. */
export function getInitial(name: string): string {
  return name.charAt(0)
}

/** Formats a rating value (returned by the API as a numeric string) to 1 decimal place. */
export function formatRating(value: string | number): string {
  return Number(value).toFixed(1)
}
