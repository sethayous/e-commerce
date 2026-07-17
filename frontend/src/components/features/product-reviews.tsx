"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Star } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { useIsAuthenticated } from "@/src/store/auth-store";

const RATING_OPTIONS = [5, 4, 3, 2, 1] as const;

export function ProductReviews({ productId }: { productId: string }) {
  const isAuthenticated = useIsAuthenticated();
  const queryClient = useQueryClient();
  const [rating, setRating] = useState(5);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [ratingOpen, setRatingOpen] = useState(false);
  const ratingMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function closeOnOutsideClick(event: MouseEvent) {
      if (
        ratingMenuRef.current &&
        !ratingMenuRef.current.contains(event.target as Node)
      ) {
        setRatingOpen(false);
      }
    }
    document.addEventListener("mousedown", closeOnOutsideClick);
    return () => document.removeEventListener("mousedown", closeOnOutsideClick);
  }, []);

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
      toast.error(
        error instanceof Error ? error.message : "Could not submit review",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="mx-auto max-w-7xl px-4 py-12">
      <div className="grid gap-8 lg:grid-cols-[1fr_22rem]">
        <div>
          <h2 className="mb-5 text-2xl font-bold text-gray-900 dark:text-white">
            Customer reviews
          </h2>
          <div className="space-y-4">
            {(reviews.data?.items ?? []).map((review) => (
              <article
                key={review.id}
                className="rounded-xl border border-gray-100 bg-white p-4 text-gray-900 dark:border-gray-800 dark:bg-gray-900 dark:text-white"
              >
                <div className="mb-2 flex items-center gap-2">
                  <div
                    className="flex text-yellow-400"
                    aria-label={`${review.rating} out of 5 stars`}
                  >
                    {Array.from({ length: 5 }).map((_, index) => (
                      <Star
                        key={index}
                        className={`h-4 w-4 ${
                          index < review.rating
                            ? "fill-current"
                            : "text-gray-200 dark:text-gray-700"
                        }`}
                      />
                    ))}
                  </div>
                  {review.is_verified_purchase && (
                    <span className="text-xs font-medium text-green-600 dark:text-green-400">
                      Verified purchase
                    </span>
                  )}
                </div>
                {review.title && (
                  <h3 className="font-semibold text-gray-900 dark:text-white">
                    {review.title}
                  </h3>
                )}
                {review.body && (
                  <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
                    {review.body}
                  </p>
                )}
                <p className="mt-2 text-xs text-gray-400 dark:text-gray-500">
                  {new Date(review.created_at).toLocaleDateString()}
                </p>
              </article>
            ))}
            {reviews.isSuccess && reviews.data.items.length === 0 && (
              <p className="rounded-xl bg-gray-50 p-6 text-sm text-gray-500 dark:bg-gray-900 dark:text-gray-400">
                No approved reviews yet.
              </p>
            )}
          </div>
        </div>

        {isAuthenticated && (
          <form
            onSubmit={submit}
            className="h-fit space-y-4 rounded-xl border border-gray-100 bg-white p-5 text-gray-900 dark:border-gray-800 dark:bg-gray-900 dark:text-white"
          >
            <h3 className="font-semibold text-gray-900 dark:text-white">
              Write a review
            </h3>

            <div ref={ratingMenuRef} className="relative">
              <label className="text-sm font-medium text-gray-700 dark:text-gray-300">
                Rating
              </label>
              <button
                type="button"
                aria-haspopup="listbox"
                aria-expanded={ratingOpen}
                onClick={() => setRatingOpen((current) => !current)}
                className="mt-2 flex min-h-11 w-full items-center justify-between rounded-lg border border-gray-200 bg-white px-3 py-2 text-left text-gray-800 transition-colors hover:border-amber-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-orange-500 dark:border-gray-700 dark:bg-gray-950 dark:text-gray-200 dark:hover:border-amber-600"
              >
                <span className="text-base leading-none" aria-label={`${rating} stars`}>
                  {"⭐".repeat(rating)}
                </span>
                <ChevronDown
                  className={`h-4 w-4 text-gray-400 transition-transform ${ratingOpen ? "rotate-180" : ""}`}
                />
              </button>

              {ratingOpen && (
                <div
                  role="listbox"
                  aria-label="Select review rating"
                  className="absolute left-0 right-0 z-20 mt-2 overflow-hidden rounded-lg border border-gray-200 bg-white shadow-xl dark:border-gray-700 dark:bg-gray-900"
                >
                  {RATING_OPTIONS.map((value) => {
                    const selected = rating === value;
                    return (
                      <button
                        key={value}
                        type="button"
                        role="option"
                        aria-selected={selected}
                        onClick={() => {
                          setRating(value);
                          setRatingOpen(false);
                        }}
                        className={`flex min-h-11 w-full items-center justify-between px-3 py-2 text-left transition-colors ${
                          selected
                            ? "bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"
                            : "text-gray-700 hover:bg-gray-50 dark:text-gray-300 dark:hover:bg-gray-800"
                        }`}
                      >
                        <span className="text-base leading-none" aria-label={`${value} stars`}>
                          {"⭐".repeat(value)}
                        </span>
                        <Check
                          className={`h-4 w-4 ${selected ? "opacity-100" : "opacity-0"}`}
                        />
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
              Title
              <input
                maxLength={255}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                className="input-base mt-1"
              />
            </label>

            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
              Review
              <textarea
                rows={4}
                value={body}
                onChange={(event) => setBody(event.target.value)}
                className="input-base mt-1 resize-y"
              />
            </label>

            <button
              disabled={submitting}
              className="w-full rounded-lg bg-orange-500 px-4 py-2.5 font-semibold text-white transition-colors hover:bg-orange-600 disabled:opacity-50"
            >
              {submitting ? "Submitting…" : "Submit review"}
            </button>
          </form>
        )}
      </div>
    </section>
  );
}
