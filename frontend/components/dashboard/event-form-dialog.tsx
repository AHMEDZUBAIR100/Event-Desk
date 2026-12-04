"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Loader2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import {
  createEvent,
  getCategories,
  getTags,
  updateEvent,
} from "@/lib/api/events";
import type { OrganizerEventRead } from "@/lib/api/types";

const MAX_EVENT_PRICE = 99_999_999.99;
const MAX_TOTAL_TICKETS = 1_000_000;

function createEventFormSchema(minTickets: number) {
  return z.object({
    title: z
      .string()
      .trim()
      .min(1, "Title is required.")
      .max(255, "Title cannot exceed 255 characters."),
    description: z.string().trim().min(1, "Description is required."),
    venue: z
      .string()
      .trim()
      .min(1, "Venue is required.")
      .max(255, "Venue cannot exceed 255 characters."),
    starts_at: z.string().min(1, "Start date and time are required."),
    price: z
      .string()
      .trim()
      .refine(
        (val) =>
          /^\d+(\.\d{1,2})?$/.test(val) &&
          Number.isFinite(Number(val)) &&
          Number(val) >= 0 &&
          Number(val) <= MAX_EVENT_PRICE,
        "Enter a valid price between 0.00 and 99,999,999.99.",
      ),
    total_tickets: z
      .string()
      .trim()
      .min(1, "Total tickets is required.")
      .refine(
        (val) => /^\d+$/.test(val),
        "Must be a non-negative whole number.",
      )
      .refine(
        (val) => {
          const parsed = Number(val);
          return Number.isSafeInteger(parsed) && parsed <= MAX_TOTAL_TICKETS;
        },
        `Total tickets cannot exceed ${MAX_TOTAL_TICKETS.toLocaleString()}.`,
      )
      .refine(
        (val) => Number(val) >= minTickets,
        `Total tickets cannot be lower than the ${minTickets} ticket(s) already sold.`,
      ),
    category_id: z.string(),
    status: z.enum(["draft", "published"]),
    tag_ids: z.array(z.string()),
  });
}

type EventFormValues = z.infer<ReturnType<typeof createEventFormSchema>>;

function toLocalDateTimeInput(isoString?: string): string {
  const date = isoString
    ? new Date(isoString)
    : new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function EventFormDialog({
  open,
  onOpenChange,
  event,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  event: OrganizerEventRead | null;
}) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const isEditing = Boolean(event);

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: getCategories,
    enabled: open,
  });

  const tagsQuery = useQuery({
    queryKey: ["tags"],
    queryFn: getTags,
    enabled: open,
  });

  const minTickets = event?.tickets_sold ?? 0;
  const schema = useMemo(() => createEventFormSchema(minTickets), [minTickets]);

  const form = useForm<EventFormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      title: "",
      description: "",
      venue: "",
      starts_at: toLocalDateTimeInput(),
      price: "25.00",
      total_tickets: "50",
      category_id: "none",
      status: "draft",
      tag_ids: [],
    },
  });

  useEffect(() => {
    if (!open) return;
    setFormError(null);
    if (event) {
      form.reset({
        title: event.title,
        description: event.description,
        venue: event.venue,
        starts_at: toLocalDateTimeInput(event.starts_at),
        price: event.price,
        total_tickets: String(event.total_tickets),
        category_id: event.category_id ?? "none",
        status: event.status === "published" ? "published" : "draft",
        tag_ids: event.tags?.map((t) => t.id) ?? [],
      });
    } else {
      form.reset({
        title: "",
        description: "",
        venue: "",
        starts_at: toLocalDateTimeInput(),
        price: "25.00",
        total_tickets: "50",
        category_id: "none",
        status: "draft",
        tag_ids: [],
      });
    }
  }, [open, event, form]);

  const saveMutation = useMutation({
    mutationFn: async (values: EventFormValues) => {
      const parsedDate = new Date(values.starts_at);
      if (Number.isNaN(parsedDate.getTime())) {
        throw new Error("Invalid start date and time.");
      }
      const isoStartsAt = parsedDate.toISOString();
      const categoryId =
        values.category_id === "none" ? null : values.category_id;
      const totalTickets = Number(values.total_tickets);

      if (event) {
        return updateEvent(event.id, {
          title: values.title,
          description: values.description,
          venue: values.venue,
          starts_at: isoStartsAt,
          price: values.price,
          total_tickets: totalTickets,
          category_id: categoryId,
          tag_ids: values.tag_ids,
          ...(event.status === "draft" && values.status === "published"
            ? { status: "published" as const }
            : {}),
        });
      }

      return createEvent({
        title: values.title,
        description: values.description,
        venue: values.venue,
        starts_at: isoStartsAt,
        price: values.price,
        total_tickets: totalTickets,
        category_id: categoryId,
        status: values.status,
        tag_ids: values.tag_ids,
      });
    },
    onMutate: () => {
      setFormError(null);
    },
    onSuccess: (saved) => {
      toast.success(isEditing ? "Event updated" : "Event created");
      onOpenChange(false);
      void queryClient.invalidateQueries({ queryKey: ["managed-events"] });
      void queryClient.invalidateQueries({ queryKey: ["events"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "stats"] });
      void queryClient.invalidateQueries({ queryKey: ["event", saved.id] });
    },
    onError: (error) => {
      setFormError(
        error instanceof ApiError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Could not save this event.",
      );
    },
  });

  const categories = categoriesQuery.data ?? [];
  const tags = tagsQuery.data ?? [];
  const selectedTagIds = form.watch("tag_ids");

  function toggleTag(tagId: string, checked: boolean) {
    const next = checked
      ? [...selectedTagIds, tagId]
      : selectedTagIds.filter((id) => id !== tagId);
    form.setValue("tag_ids", next);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!saveMutation.isPending) {
          onOpenChange(nextOpen);
        }
      }}
    >
      <DialogContent className="max-h-[90vh] max-w-xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isEditing ? "Edit event" : "Create event"}</DialogTitle>
          <DialogDescription>
            {isEditing
              ? "Update event details, capacity, or taxonomy."
              : "Create a draft or publish an event immediately."}
          </DialogDescription>
        </DialogHeader>

        <form
          onSubmit={form.handleSubmit((values) => saveMutation.mutate(values))}
          className="space-y-4"
        >
          {formError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="event-title">Title</Label>
            <Input
              id="event-title"
              placeholder="Annual Design Summit"
              aria-invalid={Boolean(form.formState.errors.title)}
              aria-describedby={
                form.formState.errors.title ? "event-title-error" : undefined
              }
              disabled={saveMutation.isPending}
              {...form.register("title")}
            />
            {form.formState.errors.title ? (
              <p
                id="event-title-error"
                role="alert"
                className="text-xs font-medium text-destructive"
              >
                {form.formState.errors.title.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="event-description">Description</Label>
            <Textarea
              id="event-description"
              placeholder="Describe what attendees can expect…"
              aria-invalid={Boolean(form.formState.errors.description)}
              aria-describedby={
                form.formState.errors.description
                  ? "event-description-error"
                  : undefined
              }
              disabled={saveMutation.isPending}
              {...form.register("description")}
            />
            {form.formState.errors.description ? (
              <p
                id="event-description-error"
                role="alert"
                className="text-xs font-medium text-destructive"
              >
                {form.formState.errors.description.message}
              </p>
            ) : null}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="event-venue">Venue</Label>
              <Input
                id="event-venue"
                placeholder="Convention Center"
                aria-invalid={Boolean(form.formState.errors.venue)}
                aria-describedby={
                  form.formState.errors.venue ? "event-venue-error" : undefined
                }
                disabled={saveMutation.isPending}
                {...form.register("venue")}
              />
              {form.formState.errors.venue ? (
                <p
                  id="event-venue-error"
                  role="alert"
                  className="text-xs font-medium text-destructive"
                >
                  {form.formState.errors.venue.message}
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="event-starts-at">Starts at</Label>
              <Input
                id="event-starts-at"
                type="datetime-local"
                aria-invalid={Boolean(form.formState.errors.starts_at)}
                aria-describedby={
                  form.formState.errors.starts_at
                    ? "event-starts-at-error"
                    : undefined
                }
                disabled={saveMutation.isPending}
                {...form.register("starts_at")}
              />
              {form.formState.errors.starts_at ? (
                <p
                  id="event-starts-at-error"
                  role="alert"
                  className="text-xs font-medium text-destructive"
                >
                  {form.formState.errors.starts_at.message}
                </p>
              ) : null}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="event-price">Price (USD)</Label>
              <Input
                id="event-price"
                type="text"
                inputMode="decimal"
                placeholder="25.00"
                aria-invalid={Boolean(form.formState.errors.price)}
                aria-describedby={
                  form.formState.errors.price ? "event-price-error" : undefined
                }
                disabled={saveMutation.isPending}
                {...form.register("price")}
              />
              {form.formState.errors.price ? (
                <p
                  id="event-price-error"
                  role="alert"
                  className="text-xs font-medium text-destructive"
                >
                  {form.formState.errors.price.message}
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="event-total-tickets">Total tickets</Label>
              <Input
                id="event-total-tickets"
                type="number"
                min={minTickets}
                max={MAX_TOTAL_TICKETS}
                aria-invalid={Boolean(form.formState.errors.total_tickets)}
                aria-describedby={
                  form.formState.errors.total_tickets
                    ? "event-total-tickets-error"
                    : undefined
                }
                disabled={saveMutation.isPending}
                {...form.register("total_tickets")}
              />
              {form.formState.errors.total_tickets ? (
                <p
                  id="event-total-tickets-error"
                  role="alert"
                  className="text-xs font-medium text-destructive"
                >
                  {form.formState.errors.total_tickets.message}
                </p>
              ) : null}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="event-category">Category</Label>
              <Controller
                control={form.control}
                name="category_id"
                render={({ field }) => (
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={saveMutation.isPending || categoriesQuery.isLoading}
                  >
                    <SelectTrigger id="event-category">
                      <SelectValue
                        placeholder={
                          categoriesQuery.isLoading
                            ? "Loading categories…"
                            : "None"
                        }
                      />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">No category</SelectItem>
                      {categories.map((cat) => (
                        <SelectItem key={cat.id} value={cat.id}>
                          {cat.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </div>

            {!event || event.status === "draft" ? (
              <div className="space-y-1.5">
                <Label htmlFor="event-status">Status</Label>
                <Controller
                  control={form.control}
                  name="status"
                  render={({ field }) => (
                    <Select
                      value={field.value}
                      onValueChange={field.onChange}
                      disabled={saveMutation.isPending}
                    >
                      <SelectTrigger id="event-status">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="draft">Draft</SelectItem>
                        <SelectItem value="published">Published</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </div>
            ) : null}
          </div>

          {categoriesQuery.isError || tagsQuery.isError ? (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs text-muted-foreground"
            >
              <span>Could not load all categories or tags.</span>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => {
                  if (categoriesQuery.isError) void categoriesQuery.refetch();
                  if (tagsQuery.isError) void tagsQuery.refetch();
                }}
              >
                Retry
              </Button>
            </div>
          ) : null}

          {tagsQuery.isLoading ? (
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Tags</legend>
              <Skeleton className="h-12 w-full rounded-md" />
            </fieldset>
          ) : tags.length > 0 ? (
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Tags</legend>
              <div className="flex max-h-28 flex-wrap gap-x-5 gap-y-2 overflow-y-auto rounded-md border p-3">
                {tags.map((tag) => (
                  <label
                    key={tag.id}
                    htmlFor={`form-tag-${tag.id}`}
                    className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground"
                  >
                    <Checkbox
                      id={`form-tag-${tag.id}`}
                      checked={selectedTagIds.includes(tag.id)}
                      onCheckedChange={(checked) =>
                        toggleTag(tag.id, checked === true)
                      }
                    />
                    {tag.name}
                  </label>
                ))}
              </div>
            </fieldset>
          ) : null}

          <DialogFooter className="pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => onOpenChange(false)}
              disabled={saveMutation.isPending}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Saving…
                </>
              ) : isEditing ? (
                "Save changes"
              ) : (
                "Create event"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
