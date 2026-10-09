# Accessibility (WCAG 2.2 AA)

Status: **partially conformant**. Target: WCAG 2.2 level AA. The public summary is at `/accesibilidad` (`views/legal/AccessibilityView.vue`, texts in `legal.accessibility.*`).

## How it was audited (V3 Fase 4, Oct 2026)

Headless Chrome over CDP against the seeded dev stack, at a 390 px phone and a 1280 px desktop width, signed out and as a citizen and a teacher. For each page the script:

- read `Accessibility.getFullAXTree` for interactive nodes and images with no accessible name;
- listed form fields with no associated label, `<img>` with no `alt`, and SVGs not hidden from assistive tech;
- measured targets (< 24 px fails AA 2.5.8; < 44 px is below the platform's own minimum for navigation and icon buttons);
- checked `<html lang>`, the document title, one `h1` and heading-level skips;
- tabbed 30 times and flagged focused elements with no outline or box-shadow;
- computed the text contrast from the computed styles (canvas-normalised colours, including Tailwind's `oklch()`).

Pages: gateway, city home, explore, heritage detail, routes list and detail, learn, lesson plan detail, lesson player, research questions, question and story, login, register, contribute, dashboard, profile, teach, teacher's plan list and plan editor.

## What was fixed

- **App shell.** A "Saltar al contenido" skip link is the first focusable element and targets `<main id="main" tabindex="-1">`. After every navigation (except in-place query changes) the page title becomes `<h1> · brand`, focus moves to the h1 (or to `<main>`) and a polite live region announces the page (`composables/useRouteAnnouncer.ts`). Before this, the title never changed.
- **Focus visible.** A global, unlayered `:focus-visible` outline fills in wherever a control uses `focus:outline-none` without drawing its own ring (Learn's context buttons had no focus indicator).
- **Reduced motion.** `prefers-reduced-motion` turns off CSS transitions and animations, smooth scrolling (`scrollBehaviorPreference()`) and Leaflet's zoom, fade and inertia (`utils/leafletMotion.ts`).
- **Targets.** The brand link, header links, account menu, bell (always 44 px now), language switcher, `AppButton` (44 px on phones), `AppInput`, filters, back buttons, route-stop links, lesson-plan links, the "Inicia sesión…" links and the footer links were all enlarged.
- **Names and labels.**
  - Search boxes and filters on Home, Explore, Routes, Learn, the teacher plan list, the plan editor and the content picker are now labelled.
  - The profile fields have `for`/`id` labels. Its switches use `role="switch"` and are named and described.
  - `AppInput` ties its label and its error to the input.
  - The SCORM format select and the duplicate-plan dialog are labelled.
  - Map markers are named after the item or stop.
  - The bell's name includes the unread count.
  - About 30 decorative SVGs got `aria-hidden`.
- **State.**
  - `aria-expanded`/`aria-controls` were added to every disclosure: content picker, question bank, group members, notifications.
  - `aria-pressed` was added to toggle and filter buttons (Explore type, view and tag filters, Learn context, profile interests, curriculum standards).
  - `aria-current` was already set on the active nav entry.
  - The account dropdown is now a plain disclosure. It had used `role="menu"` without menu keyboard support.
- **Keyboard.**
  - Profile interests were clickable `<div>`s; they are now buttons.
  - Curator queue rows were click-only; the title is now a button.
  - The wizard's image input was `display:none`; it is now focusable `sr-only`.
  - Explore cards no longer nest tag buttons inside the link.
  - Lesson-plan activities can be moved with ↑/↓ buttons, not only by dragging (2.5.7).
- **Headings.** Login and register now have an `h1`. Route and lesson-plan lists got an (sr-only) `h2` so headings don't skip a level.
- **Contrast.** Low-contrast `text-gray-400` text became `gray-500`. The phone hero has an even dark scrim, because the gradient left white text over the bright part of the photo.
- **Alt text required on image upload.** It is required in the quick contribution flow (one field per photo, the step is blocked until each has one), in the full wizard and in the curator resource editor. `components/common/AltTextField.vue` provides the field with a hint. The text is sent as `MediaFile.alt_text` with the upload, or PATCHed later for photos uploaded early by the AI assist (`services/contributionSender.ts`), and it is used as the preview's `alt`.
- **Live regions.** Errors use `role="alert"` and confirmations use `role="status"`. There is only one app-wide polite region for page changes.

Tests: `src/tests/a11y/appShell.spec.ts` (skip link, focus and title after navigation) and `src/tests/a11y/altText.spec.ts`.

## What remains (known issues)

| Page / area | Issue |
|---|---|
| Maps (home, explore, routes, viz maps) | Leaflet maps are only partly keyboard/screen-reader usable; the lists carry the same data. Leaflet's overlay SVG is exposed as an unnamed image. |
| Lesson plan list, plan editor, resource editor | Some dialogs (duplicate plan) have no focus trap or Escape. Resource-editor labels are still not tied to their fields. |
| Teacher/curator/research team screens | Not audited in depth (moderation queue/review, AI usage, study management, analysis panel). |
| Tables (curator queue, results) | Row actions rely on the title button; sortable headers are not announced. |
| Data stories / charts | ECharts canvases rely on the data-table alternative; no per-chart text summary. |
| Dense controls on desktop | Several `sm` buttons are 32 px high from `md` up (passes AA 2.5.8 at ≥ 24 px, but is below the 44 px used on phones). |
| Hero over photos | Contrast depends on the city's photo; the scrim covers typical images but is not measured per photo. |
| Rich text (Quill editor in the wizard) | The toolbar's accessibility depends on the library. |
| Exported SCORM / cmi5 packages | Not covered by this audit. |
| Dev stack only | `/users/dashboard/` answered 500 for a citizen on the Fase 3 stack (backend), so the dashboard was audited in its error state. |
