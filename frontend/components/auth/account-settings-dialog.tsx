"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { AlertCircle, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { PasswordInput } from "@/components/auth/password-input";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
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
import { updateMe } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/client";
import type { UserUpdateMe } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";

const accountSchema = z
  .object({
    full_name: z
      .string()
      .trim()
      .min(1, "Full name is required.")
      .max(255, "Full name cannot exceed 255 characters."),
    old_password: z.string().max(128, "Password cannot exceed 128 characters."),
    new_password: z.string().max(128, "Password cannot exceed 128 characters."),
  })
  .superRefine((values, ctx) => {
    const hasOld = values.old_password.length > 0;
    const hasNew = values.new_password.length > 0;
    if (hasOld !== hasNew) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: [hasNew ? "old_password" : "new_password"],
        message: "Both current and new password are required to change password.",
      });
    }
    if (hasNew) {
      if (values.new_password.length < 10) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["new_password"],
          message: "Password must be at least 10 characters.",
        });
      } else if (
        !/[A-Z]/.test(values.new_password) ||
        !/[a-z]/.test(values.new_password) ||
        !/\d/.test(values.new_password) ||
        !/[^A-Za-z0-9\s]/.test(values.new_password)
      ) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["new_password"],
          message:
            "Include uppercase, lowercase, digit, and symbol characters.",
        });
      }
    }
  });

type AccountValues = z.infer<typeof accountSchema>;

export function AccountSettingsDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { user, updateUser } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);

  const form = useForm<AccountValues>({
    resolver: zodResolver(accountSchema),
    defaultValues: {
      full_name: user?.full_name ?? "",
      old_password: "",
      new_password: "",
    },
  });

  useEffect(() => {
    if (!open || !user) return;
    setFormError(null);
    form.reset({
      full_name: user.full_name,
      old_password: "",
      new_password: "",
    });
  }, [open, user, form]);

  const mutation = useMutation({
    mutationFn: (values: AccountValues) => {
      const payload: UserUpdateMe = {};
      if (user && values.full_name.trim() !== user.full_name) {
        payload.full_name = values.full_name.trim();
      }
      if (values.old_password && values.new_password) {
        payload.old_password = values.old_password;
        payload.new_password = values.new_password;
      }
      if (
        payload.full_name === undefined &&
        payload.new_password === undefined
      ) {
        throw new Error("Update your display name or enter a new password.");
      }
      return updateMe(payload);
    },
    onMutate: () => {
      setFormError(null);
    },
    onSuccess: (updated, values) => {
      updateUser(updated);
      toast.success(
        values.new_password
          ? "Profile and password updated"
          : "Profile updated",
      );
      onOpenChange(false);
    },
    onError: (error) => {
      setFormError(
        error instanceof ApiError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Could not update your account.",
      );
    },
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!mutation.isPending) {
          onOpenChange(next);
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Account settings</DialogTitle>
          <DialogDescription>
            Update your display name or change your password. Changing your
            password revokes all existing refresh sessions.
          </DialogDescription>
        </DialogHeader>

        <form
          onSubmit={form.handleSubmit((values) => mutation.mutate(values))}
          className="space-y-4"
        >
          {formError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="account-full-name">Full name</Label>
            <Input
              id="account-full-name"
              disabled={mutation.isPending}
              aria-invalid={Boolean(form.formState.errors.full_name)}
              {...form.register("full_name")}
            />
            {form.formState.errors.full_name ? (
              <p role="alert" className="text-xs font-medium text-destructive">
                {form.formState.errors.full_name.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="account-old-password">
              Current password (optional)
            </Label>
            <PasswordInput
              id="account-old-password"
              autoComplete="current-password"
              disabled={mutation.isPending}
              aria-invalid={Boolean(form.formState.errors.old_password)}
              {...form.register("old_password")}
            />
            {form.formState.errors.old_password ? (
              <p role="alert" className="text-xs font-medium text-destructive">
                {form.formState.errors.old_password.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="account-new-password">New password (optional)</Label>
            <PasswordInput
              id="account-new-password"
              autoComplete="new-password"
              disabled={mutation.isPending}
              aria-invalid={Boolean(form.formState.errors.new_password)}
              {...form.register("new_password")}
            />
            {form.formState.errors.new_password ? (
              <p role="alert" className="text-xs font-medium text-destructive">
                {form.formState.errors.new_password.message}
              </p>
            ) : null}
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => onOpenChange(false)}
              disabled={mutation.isPending}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Saving…
                </>
              ) : (
                "Save changes"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
