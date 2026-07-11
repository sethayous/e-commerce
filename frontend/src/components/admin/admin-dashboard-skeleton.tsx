/** Pulsing placeholder shown while the guard check and initial queries are in flight. */
export function AdminDashboardSkeleton() {
  return (
    <div className="max-w-7xl mx-auto px-4 py-8 animate-pulse space-y-4">
      {Array.from({ length: 5 }).map((_, i) => (
        <div key={i} className="h-20 bg-gray-100 dark:bg-gray-800 rounded-xl" />
      ))}
    </div>
  )
}
