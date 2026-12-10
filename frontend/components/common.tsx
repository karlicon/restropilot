"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { CircleAlert, Inbox, X } from "lucide-react";
import { Button } from "./ui/button";

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={21} />
      {children}
    </div>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return message ? (
    <div className="error" role="alert">
      <span className="inline">
        <CircleAlert size={15} />
        {message}
      </span>
    </div>
  ) : null;
}

export function Modal({
  title,
  onClose,
  children,
  drawer = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={"dialog " + (drawer ? "dialog-drawer" : "")}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="panel modal">
        <div className="panel-head">
          <h2>{title}</h2>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Close"
            onClick={onClose}
          >
            <X size={18} />
          </Button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </dialog>
  );
}

export function Field({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      {label}
      {children}
    </label>
  );
}
