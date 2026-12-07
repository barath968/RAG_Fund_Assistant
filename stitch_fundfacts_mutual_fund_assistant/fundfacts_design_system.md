---
name: "FundFacts — Institutional Paper"
description: "A calm, trust-first editorial design system for a facts-only mutual fund FAQ assistant built on warm paper surfaces, deep ink-teal accents, and crisp humanist typography."
---

## Overview

FundFacts is a facts-only mutual fund FAQ assistant built for retail investors and support teams in India. Its visual language embodies **calm institutional trust and modern editorial clarity** — closer to a well-crafted public-finance reference manual than a fintech trading terminal or flashy AI chatbot.

The interface prioritizes generous whitespace, scannable short-form answers, clear source attribution, and calm compliance boundaries. Decorative gradients, neon glows, dark-mode-first drama, and playful bot metaphors are strictly avoided.

## Colors

The palette pairs a deep ink-teal primary (`#003441` / `#0F4C5C`) with warm paper-neutral surfaces (`#F9F9FA`, `#FFFFFF`, `#F3F4F5`) and muted slate-teal secondary tones. Semantic state containers distinguish factual answers from calm advisory refusals, performance redirects, and privacy-first PII blocks without alarmist visual noise.

- **Primary:** Deep ink-teal for primary actions, active navigation, and verified source links.
- **Secondary:** Muted slate-teal for scheme tags, metadata, and secondary controls.
- **Tertiary / Warning:** Warm ochre-amber used calmly for advisory refusals and scope boundaries — never error-red alarmism.
- **Error:** Reserved strictly for firm privacy-first PII refusals.

```yaml
colors:
  warning: "#6E4600"
  on-warning: "#FFFFFF"
  warning-container: "#FFF4E0"
  on-warning-container: "#4A2E00"
  info: "#0F4C5C"
  on-info: "#FFFFFF"
  info-container: "#E6F2F5"
  on-info-container: "#003441"
  light:
    primary: "#003441"
    on-primary: "#FFFFFF"
    primary-container: "#0F4C5C"
    on-primary-container: "#E0F4FD"
    secondary: "#4E6168"
    on-secondary: "#FFFFFF"
    secondary-container: "#CFE3EB"
    on-secondary-container: "#21333A"
    tertiary: "#482700"
    on-tertiary: "#FFFFFF"
    tertiary-container: "#FFEEE0"
    on-tertiary-container: "#492901"
    error: "#93000A"
    on-error: "#FFFFFF"
    error-container: "#FFEDEA"
    on-error-container: "#690005"
    background: "#FAF9F6"
    on-background: "#191C1D"
    surface: "#FAF9F6"
    surface-dim: "#E6E4DF"
    surface-bright: "#FFFFFF"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F4F2ED"
    surface-container: "#EDEBE5"
    surface-container-high: "#E6E4DD"
    surface-container-highest: "#DFDDD6"
    on-surface: "#191C1D"
    surface-variant: "#DCE4E7"
    on-surface-variant: "#40484B"
    outline: "#70787C"
    outline-variant: "#C8CFD2"
    inverse-surface: "#2E3132"
    inverse-on-surface: "#F0F1F2"
    inverse-primary: "#9ACEE1"
  dark:
    primary: "#9ACEE1"
    on-primary: "#003542"
    primary-container: "#0F4C5C"
    on-primary-container: "#DCF5FF"
    secondary: "#B6CAD2"
    on-secondary: "#21333A"
    secondary-container: "#394C53"
    on-secondary-container: "#D2E6EE"
    tertiary: "#F3BC87"
    on-tertiary: "#492901"
    tertiary-container: "#623D13"
    on-tertiary-container: "#FFEEE0"
    error: "#FFB4AB"
    on-error: "#690005"
    error-container: "#93000A"
    on-error-container: "#FFDAD6"
    background: "#111415"
    on-background: "#E1E2E4"
    surface: "#111415"
    surface-dim: "#111415"
    surface-bright: "#37393B"
    surface-container-lowest: "#0C0F10"
    surface-container-low: "#191C1D"
    surface-container: "#1D2021"
    surface-container-high: "#282A2B"
    surface-container-highest: "#333536"
    on-surface: "#E1E2E4"
    surface-variant: "#40484B"
    on-surface-variant: "#C0C8CB"
    outline: "#8A9295"
    outline-variant: "#40484B"
    inverse-surface: "#E1E2E4"
    inverse-on-surface: "#2E3132"
    inverse-primary: "#306576"
```

## Typography

Typography pairs **Crimson Pro** (a warm, authoritative serif) for the brand mark and welcome headlines with **Lato** (a clear humanist sans-serif) for all conversational text, labels, and controls, and **Source Code Pro** for ISINs, timestamps, and citation metadata.

```yaml
typography:
  display-lg:
    fontFamily: "Crimson Pro"
    fontSize: 38px
    fontWeight: 600
    lineHeight: 44px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Crimson Pro"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Crimson Pro"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 30px
    letterSpacing: -0.2px
  headline-sm:
    fontFamily: "Lato"
    fontSize: 18px
    fontWeight: 700
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Lato"
    fontSize: 16px
    fontWeight: 700
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Lato"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 26px
    letterSpacing: 0px
  body-md:
    fontFamily: "Lato"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 23px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Lato"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 19px
    letterSpacing: 0.1px
  label-lg:
    fontFamily: "Lato"
    fontSize: 14px
    fontWeight: 700
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Lato"
    fontSize: 13px
    fontWeight: 700
    lineHeight: 18px
    letterSpacing: 0.15px
  label-sm:
    fontFamily: "Lato"
    fontSize: 12px
    fontWeight: 700
    lineHeight: 16px
    letterSpacing: 0.25px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop layouts use a calm, centered reading column (`max-w-3xl`, 768px) inside a clean app shell with an optional collapsible 260px session-history sidebar. Mobile layouts (`390px`) stack cleanly with a sticky top bar, persistent disclaimer strip, and a pinned bottom composer. Spacing follows a strict 4px/8px rhythm.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 48px
  page-margin: 24px
```

## Elevation & Depth

FundFacts uses **tonal layering and crisp hairline borders** (`outline-variant`) rather than heavy drop shadows. The main canvas sits on warm off-white paper (`surface`), interactive cards and assistant answer blocks sit on pure white (`surface-container-lowest`) with a `1px` `outline-variant` border, and the sticky disclaimer bar uses `surface-container-low` to stay legible without competing with the conversation.

## Shapes

Corners are restrained and structured: `12px` (`md`) for answer cards and the composer box, `8px` (`DEFAULT`) for example question chips and buttons, and `9999px` (`full`) for compact scheme tags and status pills.

```yaml
rounded:
  sm: 4px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Motion is minimal and intentional: a gentle opacity + 6px vertical settle for newly arriving messages, and a calm opacity pulse for the loading indicator. No bouncing avatars, no confetti, and no decorative loops.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  message-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone:** Plain, precise, respectful, and India retail-investor friendly.
- **Forbidden phrases:** Never use "Buy now", "Best fund", "Recommended for you", "High returns", or "Guaranteed".
- **Answer discipline:** Factual answers are at most 3 sentences, cite exactly one Groww scheme URL, and end with `Last updated from sources: <date>`.
- **Refusal discipline:** Advisory, performance, PII, and out-of-scope refusals are calm, direct, and never echo sensitive user input.
- **Dates & numbers:** Use `6 Apr 2026` date format and `tabular-nums` for percentages, rupee amounts, and NAVs.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Banner** → `@components/banner.html` — `banner-info`, `banner-with-action`, `banner-dismissible`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Modal** → `@components/modal.html` — `modal-standard`, `modal-alert`, `modal-drawer`
