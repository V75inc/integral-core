/**
 * ConnectorInstallSheet — label, connection mode, and Advanced Options.
 */

import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const installMock = vi.fn();

vi.mock("../../../../api/connectors", () => ({
  MCP_OAUTH_MESSAGE_TYPE: "integral:mcp-oauth",
  connectorsApi: {
    installFromCatalog: (...args: unknown[]) => installMock(...args),
  },
}));

vi.mock("../../../../context/ToastContext", () => ({
  useToast: () => ({ showToast: vi.fn() }),
}));

import { ConnectorInstallSheet } from "../ConnectorInstallSheet";
import type { CatalogEntry } from "../../../../api/connectors";

const entry = {
  slug: "drive_native",
  display_name: "Google Drive",
  description: "Drive tools.",
  category: "native",
  kind: "sync",
  icon: "google_drive",
  vetted: true,
  auth: {
    type: "oauth2",
    fields: [
      { name: "client_id", label: "Client ID", secret: false, required: false },
      {
        name: "client_secret",
        label: "Client secret",
        secret: true,
        required: false,
      },
    ],
  },
  platform_configured: ["client_id", "client_secret"],
} as unknown as CatalogEntry;

function renderSheet() {
  return render(
    <ConnectorInstallSheet
      entry={entry}
      onClose={() => undefined}
      onInstalled={() => undefined}
    />,
  );
}

describe("ConnectorInstallSheet", () => {
  beforeEach(() => {
    installMock.mockReset();
  });

  it("connects a managed OAuth account with email and no application credentials", async () => {
    installMock.mockResolvedValue({ action: "created", slug: "mail-fixture" });
    render(<ConnectorInstallSheet entry={{
      ...entry, slug: "mail-fixture", display_name: "Mailbox", kind: "mcp", transport: "stdio",
      auth: { type: "oauth2", fields: [
        {name: "account_email", label: "Email address", required: false, secret: false},
        ...entry.auth.fields,
      ]},
    }} onClose={() => undefined} onInstalled={() => undefined} />);
    expect(screen.queryByText("Client ID")).not.toBeInTheDocument();
    expect(screen.queryByText(/Paste Client ID/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Intuit sign-in/)).not.toBeInTheDocument();
    expect(screen.getByText(/Application setup is managed by your server/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Email address"), {target: {value: "inbox@example.com"}});
    fireEvent.click(screen.getByRole("button", {name: /connect/i}));
    await waitFor(() => expect(installMock).toHaveBeenCalledWith("mail-fixture", {
      secrets: {account_email: "inbox@example.com"}, label: undefined, connection_mode: "per_user",
    }));
  });

  it("reports connected only for the opened popup and pending connector", async () => {
    const popup = {closed: false} as Window;
    const open = vi.spyOn(window, "open").mockReturnValue(popup);
    const installed = vi.fn();
    installMock.mockResolvedValue({action: "oauth", slug: "mail-fixture",
      consent_url: "https://login.example.com/authorize", connector: {id: "pending-connection"}});
    try {
      render(<ConnectorInstallSheet entry={{...entry, slug: "mail-fixture", kind: "mcp", transport: "stdio"}}
        onClose={() => undefined} onInstalled={installed} />);
      fireEvent.click(screen.getByRole("button", {name: /connect/i}));
      await waitFor(() => expect(open).toHaveBeenCalledTimes(1));
      expect(await screen.findByText(/Complete sign-in in the popup/)).toBeInTheDocument();
      const notify = (source: Window, id: string) => window.dispatchEvent(new MessageEvent("message", {
        origin: window.location.origin, source,
        data: {type: "integral:mcp-oauth", ok: true, connector: {id}},
      }));
      notify({} as Window, "pending-connection");
      notify(popup, "other-connection");
      expect(installed).not.toHaveBeenCalled();
      notify(popup, "pending-connection");
      await waitFor(() => expect(installed).toHaveBeenCalledTimes(1));
    } finally { open.mockRestore(); }
  });

  it("hides platform-configured fields behind Advanced Options", () => {
    renderSheet();
    expect(screen.queryByText("Client ID")).toBeNull();
    expect(
      screen.getByRole("button", { name: /advanced options/i }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /advanced options/i }));
    expect(screen.getByText("Client ID")).toBeInTheDocument();
  });

  it("submits the Workspace choice as the existing shared mode", async () => {
    installMock.mockResolvedValue({ action: "created", slug: "drive_native" });
    renderSheet();
    fireEvent.change(screen.getByPlaceholderText("Google Drive"), {
      target: { value: "Team Drive" },
    });
    fireEvent.click(screen.getByRole("radio", { name: /workspace/i }));
    fireEvent.click(screen.getByRole("button", { name: /connect/i }));
    await waitFor(() => expect(installMock).toHaveBeenCalledTimes(1));
    expect(installMock).toHaveBeenCalledWith("drive_native", {
      secrets: {},
      label: "Team Drive",
      connection_mode: "shared",
    });
  });

  it("defaults to per-user mode without a label", async () => {
    installMock.mockResolvedValue({ action: "created", slug: "drive_native" });
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: /connect/i }));
    await waitFor(() => expect(installMock).toHaveBeenCalledTimes(1));
    expect(installMock).toHaveBeenCalledWith("drive_native", {
      secrets: {},
      label: undefined,
      connection_mode: "per_user",
    });
  });

  it("hides the mode picker and forces per-user when sharing is not allowed", async () => {
    installMock.mockResolvedValue({ action: "created", slug: "drive_native" });
    render(
      <ConnectorInstallSheet
        entry={entry}
        sharingAllowed={false}
        onClose={() => undefined}
        onInstalled={() => undefined}
      />,
    );
    expect(screen.queryByRole("radiogroup")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /connect/i }));
    await waitFor(() => expect(installMock).toHaveBeenCalledTimes(1));
    expect(installMock).toHaveBeenCalledWith("drive_native", {
      secrets: {},
      label: undefined,
      connection_mode: "per_user",
    });
  });

  it("hides catalog-advanced fields until the toggle", async () => {
    installMock.mockResolvedValue({ action: "created", slug: "quickbooks" });
    render(
      <ConnectorInstallSheet
        entry={
          {
            ...entry,
            slug: "quickbooks",
            display_name: "QuickBooks",
            auth: {
              type: "oauth2",
              fields: [
                ...entry.auth.fields,
                {
                  name: "environment",
                  label: "Environment (sandbox or production)",
                  secret: false,
                  required: false,
                  advanced: true,
                },
              ],
            },
            platform_configured: [],
          } as unknown as CatalogEntry
        }
        onClose={() => undefined}
        onInstalled={() => undefined}
      />,
    );
    expect(screen.queryByText(/environment \(sandbox/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /advanced options/i }));
    expect(screen.getByText(/environment \(sandbox/i)).toBeInTheDocument();
  });

  it("renders a toggle only when the field declares that control", () => {
    render(
      <ConnectorInstallSheet
        entry={
          {
            ...entry,
            slug: "acme",
            display_name: "Acme",
            platform_configured: [],
            auth: {
              type: "api_key",
              fields: [
                {
                  name: "QUICKBOOKS_DISABLE_SOMETHING",
                  label: "Named disable",
                  secret: false,
                  required: false,
                },
                {
                  name: "QUICKBOOKS_DISABLE_WRITE",
                  label: "Disable create tools (true/false)",
                  secret: false,
                  required: false,
                },
                {
                  name: "pause_sync",
                  label: "Pause sync",
                  secret: false,
                  required: false,
                  control: "toggle",
                },
              ],
            },
          } as unknown as CatalogEntry
        }
        onClose={() => undefined}
        onInstalled={() => undefined}
      />,
    );
    expect(screen.getByRole("button", { name: "Pause sync" })).toHaveAttribute(
      "aria-pressed",
    );
    expect(screen.queryByRole("button", { name: "Named disable" })).toBeNull();
    expect(screen.getByText("Named disable")).toBeInTheDocument();
    expect(screen.getByText("Disable create tools (true/false)")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Disable create tools" }),
    ).toBeNull();
  });
});
