import { Link, createFileRoute } from "@tanstack/react-router"

import { requireGuest } from "../lib/session"

export const Route = createFileRoute("/")({
  beforeLoad: async ({ context }) => {
    await requireGuest(context.queryClient)
  },
  component: SplashPage
})

const FEATURES = [
  {
    tag: "01 · Command center",
    title: "The whole tournament on one page",
    body: "A scorecard, a live or next-game spotlight, all four regions and the full 63-game bracket tree with connector lines. Open any game for its projection and bracket path."
  },
  {
    tag: "02 · Your bracket",
    title: "Pick every game to the champion",
    body: "Choose winners from the Round of 64 to the title game, or start from the model's picks. Picks score 1, 2, 4, 8, 16 or 32 points by round. They save to your account, follow you to other devices and count only when saved before tip-off."
  },
  {
    tag: "03 · Probability lab",
    title: "Run 10,000 futures",
    body: "Test your saved bracket with the same team ratings as the worker. See title chance, expected score, the middle 80% range and the odds of a perfect path. No betting and no market prices."
  },
  {
    tag: "04 · Honest model",
    title: "Graded only on pregame calls",
    body: "Every projection is stored before tip-off and graded after the final whistle. The model page shows accuracy, Brier score, log loss, calibration and results by round."
  },
  {
    tag: "05 · Live updates",
    title: "Scores move without polling",
    body: "The server pushes score and status changes over one live stream. The board updates when the data changes, with no timer refresh and no page reload."
  },
  {
    tag: "06 · News and tone",
    title: "Headlines with honest context",
    body: "Read the latest ESPN stories, filter them by tone and see a team average. Tone is a word-list score from the headline and summary. It is not a fan poll or a locker-room report."
  }
]

const STEPS = [
  {
    number: "1",
    title: "Create your account",
    body: "Use a name, an email and a password of at least 8 characters. No email confirmation is needed."
  },
  {
    number: "2",
    title: "Fill out your bracket",
    body: "Pick every game, or start from the model's picks and change what you see differently. Your bracket saves to your account and syncs across devices."
  },
  {
    number: "3",
    title: "Watch the field move",
    body: "Follow official results as they land and run 10,000 futures to see how your bracket can finish."
  }
]

function SplashPage() {
  return (
    <div className="page splash-page">
      <section className="arena-hero splash-hero">
        <span className="arena-hero__year" aria-hidden="true">
          2026
        </span>
        <div className="arena-hero__copy">
          <p className="eyebrow">NCAA tournament · Live bracket board</p>
          <h1>
            Own the <span>bracket.</span>
          </h1>
          <p className="arena-hero__lede">
            Pick every game in the field. Follow live scores and model win chances as they change.
            Run 10,000 futures before the next tip.
          </p>
          <div className="splash-cta">
            <Link to="/register" className="button">
              Create free account
            </Link>
            <Link to="/login" className="button ghost">
              Sign in
            </Link>
          </div>
          <div className="arena-chips">
            <span className="arena-chip">63 games</span>
            <span className="arena-chip">6 rounds</span>
            <span className="arena-chip">10,000 futures</span>
            <span className="arena-chip arena-chip--live">
              <i className="arena-chip__dot" aria-hidden="true" />
              Live updates
            </span>
          </div>
        </div>

        <aside className="splash-preview" aria-label="Sample bracket board preview">
          <div className="splash-preview__top">
            <span className="eyebrow">Your card</span>
            <span className="splash-preview__live">
              <i aria-hidden="true" /> Live
            </span>
          </div>
          <div className="splash-preview__score">
            <strong>92</strong>
            <span>points</span>
          </div>
          <div className="splash-preview__grid">
            <div>
              <span>Possible</span>
              <strong>+128</strong>
            </div>
            <div>
              <span>Picks</span>
              <strong>63/63</strong>
            </div>
            <div>
              <span>Path</span>
              <strong>18.4%</strong>
            </div>
          </div>
          <div className="splash-preview__match">
            <div className="splash-preview__team is-picked">
              <span className="splash-preview__seed">1</span>
              <b>Duke</b>
              <em>71.2%</em>
            </div>
            <div className="splash-preview__team">
              <span className="splash-preview__seed">16</span>
              <b>Siena</b>
              <em>28.8%</em>
            </div>
          </div>
          <p className="splash-preview__note">
            Sample board. Live data comes from the NCAA feed and the worker model.
          </p>
        </aside>
      </section>

      <section className="splash-section" aria-label="What the app does">
        <div className="splash-section__head">
          <p className="eyebrow">What the board does</p>
          <h2>One place for the bracket, the model and the news</h2>
          <p>
            Live Sports Board is a full NCAA tournament companion. It shows official results and
            honest model projections side by side, then lets you build and test your own bracket.
          </p>
        </div>
        <div className="splash-features">
          {FEATURES.map((feature) => (
            <article key={feature.tag} className="feature-card">
              <span className="feature-card__tag">{feature.tag}</span>
              <h3>{feature.title}</h3>
              <p>{feature.body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="splash-section" aria-label="How it works">
        <div className="splash-section__head">
          <p className="eyebrow">How it works</p>
          <h2>From sign-up to your first bracket in a minute</h2>
        </div>
        <div className="splash-steps">
          {STEPS.map((step) => (
            <article key={step.number} className="step-card">
              <span className="step-card__num" aria-hidden="true">
                {step.number}
              </span>
              <h3>{step.title}</h3>
              <p>{step.body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="panel splash-honesty" aria-label="How the data works">
        <div>
          <p className="eyebrow">Built on honest data</p>
          <h2>Official results and model output stay apart</h2>
        </div>
        <div>
          <p>
            Official scores and winners come from the NCAA feed. Projections are model output, not
            official data. The model uses efficiency margin, schedule strength, recent form and a
            seed prior. It does not use injuries, private information or betting markets.
          </p>
          <p>
            Your account stores your name, email address, a bcrypt password hash and your bracket
            picks. Picks follow your account across devices, and this browser keeps a copy as a
            fallback.
          </p>
        </div>
      </section>

      <section className="splash-band">
        <div>
          <h2>Ready to fill out your bracket?</h2>
          <p>Create a free account and open the live board. Sign in keeps your session for 12 hours.</p>
        </div>
        <div className="splash-cta">
          <Link to="/register" className="button">
            Create free account
          </Link>
          <Link to="/login" className="button ghost">
            Sign in
          </Link>
        </div>
      </section>

      <p className="muted small splash-ops-link">
        Team operator? <Link to="/ops">Open the Ops page to sign in.</Link>
      </p>
    </div>
  )
}
