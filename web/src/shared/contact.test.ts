import { describe, expect, it } from "vitest";
import { CONTACT_EMAIL, contactMailto } from "./contact";

describe("contact channel", () => {
  it("publishes the dedicated domain email address", () => {
    expect(CONTACT_EMAIL).toBe("contacto@pricor.com.ar");
  });

  it("builds a plain mailto link when no subject is passed", () => {
    expect(contactMailto()).toBe("mailto:contacto@pricor.com.ar");
  });

  it("encodes an optional subject into the mailto link", () => {
    expect(contactMailto("Lista de proveedor para revisar")).toBe(
      "mailto:contacto@pricor.com.ar?subject=Lista%20de%20proveedor%20para%20revisar",
    );
  });
});
