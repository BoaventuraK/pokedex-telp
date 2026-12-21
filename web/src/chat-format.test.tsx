import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { formatAssistantResponse } from "./chat-format";

describe("formatAssistantResponse", () => {
  it("renders markdown headings, emphasis, lists, and tables without raw syntax", () => {
    const markdown = [
      "#### **Base Stats Comparison**",
      "",
      "- **Pikachu:** Electric",
      "- **Raichu:** Electric",
      "",
      "| Stat | Pikachu | Raichu | Difference |",
      "| :--- | :---: | ---: | --- |",
      "| **HP** | 35 | 60 | +25 (Raichu) |",
    ].join("\n");

    const html = renderToStaticMarkup(formatAssistantResponse(markdown));

    expect(html).toContain("<h4><strong>Base Stats Comparison</strong></h4>");
    expect(html).toContain("<ul>");
    expect(html).toContain("<strong>Pikachu:</strong> Electric");
    expect(html).toContain("<table>");
    expect(html).toContain("<th style=\"text-align:center\">Pikachu</th>");
    expect(html).toContain("<td style=\"text-align:right\">60</td>");
    expect(html).not.toContain("**");
    expect(html).not.toContain("| :---");
  });

  it("renders approved PokéAPI sprite images and omits images from other hosts", () => {
    const markdown = [
      "![Pikachu Sprite](https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/25.png)",
      "![Unexpected image](https://example.com/image.png)",
    ].join("\n");

    const html = renderToStaticMarkup(formatAssistantResponse(markdown));

    expect(html).toContain("src=\"https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/25.png\"");
    expect(html).toContain("alt=\"Pikachu Sprite\"");
    expect(html).toContain("referrerPolicy=\"no-referrer\"");
    expect(html).toContain("Unexpected image");
    expect(html).not.toContain("src=\"https://example.com/image.png\"");
  });

  it("renders common inline LaTeX operators as readable math symbols", () => {
    const markdown = "Neutral ($1.0\\times$ multiplier)\n$35 - 73 \\le 0$ / 35";

    const html = renderToStaticMarkup(formatAssistantResponse(markdown));

    expect(html).toContain("<span class=\"assistant-math\">1.0 ×</span>");
    expect(html).toContain("<span class=\"assistant-math\">35 − 73 ≤ 0</span>");
    expect(html).not.toContain("\\times");
    expect(html).not.toContain("\\le");
  });
});
