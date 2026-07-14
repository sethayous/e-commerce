"use client";

import { FormEvent, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Star } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { useIsAuthenticated } from "@/src/store/auth-store";

export function ProductReviews({ productId }: { productId: string }) {
  const isAuthenticated = useIsAuthenticated();
  const queryClient = useQueryClient();
  const [rating, setRating] = useState(5);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const reviews = useQuery({
    queryKey: ["reviews", productId],
    queryFn: () => api.reviews.list(productId, 1, 20),
    staleTime: 60_000,
  });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    try {
      await api.reviews.create(productId, {
        rating,
        title: title.trim() || null,
        body: body.trim() || null,
      });
      setTitle("");
      setBody("");
      setRating(5);
      await queryClient.invalidateQueries({ queryKey: ["reviews", productId] });
      toast.success("Review submitted");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not submit review");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="mx-auto max-w-7xl px-4 py-12">
      <div className="grid gap-8 lg:grid-cols-[1fr_22rem]">
        <div>
          <h2 className="mb-5 text-2xl font-bold text-gray-900 dark:text-white">Customer reviews</h2>
          <div className="space-y-4">
            {(reviews.data?.items ?? []).map((review) => (
              <article key={review.id} className="rounded-xl border border-gray-100 p-4 dark:border-gray-800">
                <div className="mb-2 flex items-center gap-2">
                  <div className="flex text-yellow-400">{Array.from({ length: 5 }).map((_, index) => <Star key={index} className={`h-4 w-4 ${index < review.rating ? "fill-current" : "text-gray-200"}`} />)}</div>
                  {review.is_verified_purchase && <span className="text-xs font-medium text-green-600">Verified purchase</span>}
                </div>
                {review.title && <h3 className="font-semibold">{review.title}</h3>}
                {review.body && <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">{review.body}</p>}
                <p className="mt-2 text-xs text-gray-400">{new Date(review.created_at).toLocaleDateString()}</p>
              </article>
            ))}
            {reviews.isSuccess && reviews.data.items.length === 0 && <p className="rounded-xl bg-gray-50 p-6 text-sm text-gray-500 dark:bg-gray-900">No approved reviews yet.</p>}
          </div>
        </div>

        {isAuthenticated && (
          <form onSubmit={submit} className="h-fit space-y-4 rounded-xl border border-gray-100 bg-white p-5 dark:border-gray-800 dark:bg-gray-900">
            <h3 className="font-semibold">Write a review</h3>
            <label className="block text-sm">Rating<select value={rating} onChange={(event) => setRating(Number(event.target.value))} className="mt-1 w-full rounded-lg border border-gray-200 bg-transparent px-3 py-2 dark:border-gray-700">{[5, 4, 3, 2, 1].map((value) => <option key={value} value={value}>{value} stars</option>)}</select></label>
            <label className="block text-sm">Title<input maxLength={255} value={title} onChange={(event) => setTitle(event.target.value)} className="mt-1 w-full rounded-lg border border-gray-200 bg-transparent px-3 py-2 dark:border-gray-700" /></label>
            <label className="block text-sm">Review<textarea rows={4} value={body} onChange={(event) => setBody(event.target.value)} className="mt-1 w-full rounded-lg border border-gray-200 bg-transparent px-3 py-2 dark:border-gray-700" /></label>
            <button disabled={submitting} className="w-full rounded-lg bg-orange-500 px-4 py-2.5 font-semibold text-white disabled:opacity-50">{submitting ? "Submitting…" : "Submit review"}</button>
          </form>
        )}
      </div>
    </section>
  );
}
