interface StarSpec {
  id: number;
  top: string;
  left: string;
  size: string;
  delay: string;
  duration: string;
}

const NIGHT_STARS: StarSpec[] = [
  { id: 1, top: "8%", left: "12%", size: "2px", delay: "0s", duration: "3.4s" },
  {
    id: 2,
    top: "14%",
    left: "34%",
    size: "3px",
    delay: "0.9s",
    duration: "4.2s",
  },
  {
    id: 3,
    top: "10%",
    left: "62%",
    size: "2px",
    delay: "1.4s",
    duration: "3.8s",
  },
  {
    id: 4,
    top: "20%",
    left: "84%",
    size: "3px",
    delay: "0.4s",
    duration: "4.6s",
  },
  {
    id: 5,
    top: "32%",
    left: "22%",
    size: "2px",
    delay: "1.8s",
    duration: "3.9s",
  },
  {
    id: 6,
    top: "28%",
    left: "50%",
    size: "2px",
    delay: "2.1s",
    duration: "4.4s",
  },
  {
    id: 7,
    top: "42%",
    left: "76%",
    size: "3px",
    delay: "0.7s",
    duration: "3.5s",
  },
  {
    id: 8,
    top: "55%",
    left: "15%",
    size: "2px",
    delay: "1.2s",
    duration: "4.8s",
  },
  {
    id: 9,
    top: "64%",
    left: "44%",
    size: "2px",
    delay: "2.6s",
    duration: "3.7s",
  },
  {
    id: 10,
    top: "72%",
    left: "88%",
    size: "3px",
    delay: "1.5s",
    duration: "4.1s",
  },
  {
    id: 11,
    top: "84%",
    left: "26%",
    size: "2px",
    delay: "0.3s",
    duration: "4.5s",
  },
  {
    id: 12,
    top: "88%",
    left: "66%",
    size: "2px",
    delay: "2.0s",
    duration: "3.6s",
  },
];

export function AmbientBackdrop({
  variant = "vivid",
}: {
  variant?: "vivid" | "subtle";
}) {
  const opacityClass = variant === "vivid" ? "opacity-100" : "opacity-65";

  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none fixed inset-0 -z-10 overflow-hidden transition-opacity duration-500 ${opacityClass}`}
    >
      {/* Subtle architectural coordinate grid */}
      <div className="absolute inset-0 bg-[linear-gradient(to_right,rgba(99,102,241,0.05)_1px,transparent_1px),linear-gradient(to_bottom,rgba(99,102,241,0.05)_1px,transparent_1px)] bg-[size:48px_48px] dark:bg-[linear-gradient(to_right,rgba(129,140,248,0.07)_1px,transparent_1px),linear-gradient(to_bottom,rgba(129,140,248,0.07)_1px,transparent_1px)]" />

      {/* Daylight atmosphere: warm morning sun halo + airy sky wisps */}
      <div className="dark:hidden">
        <div className="animate-sun-pulse absolute -top-28 -right-24 h-96 w-96 rounded-full bg-[radial-gradient(circle,rgba(251,191,36,0.34)_0%,rgba(251,191,36,0.08)_48%,transparent_72%)] blur-2xl" />
        <div className="animate-aurora-slow absolute -top-24 -left-24 h-[28rem] w-[28rem] rounded-full bg-[radial-gradient(circle,rgba(99,102,241,0.22)_0%,rgba(56,189,248,0.12)_50%,transparent_75%)] blur-3xl" />
        <div className="animate-aurora-reverse absolute -bottom-32 right-1/4 h-[26rem] w-[26rem] rounded-full bg-[radial-gradient(circle,rgba(14,165,233,0.18)_0%,rgba(167,139,250,0.12)_55%,transparent_75%)] blur-3xl" />
      </div>

      {/* Night atmosphere: indigo/cyan aurora waves + twinkling starfield */}
      <div className="hidden dark:block">
        <div className="animate-aurora-slow absolute -top-32 -left-24 h-[34rem] w-[34rem] rounded-full bg-[radial-gradient(circle,rgba(99,102,241,0.28)_0%,rgba(79,70,229,0.10)_45%,transparent_74%)] blur-3xl" />
        <div className="animate-aurora-reverse absolute -bottom-28 -right-20 h-[32rem] w-[32rem] rounded-full bg-[radial-gradient(circle,rgba(6,182,212,0.22)_0%,rgba(139,92,246,0.10)_50%,transparent_74%)] blur-3xl" />
        <div className="animate-aurora-slow absolute top-1/3 left-1/2 h-72 w-72 -translate-x-1/2 rounded-full bg-[radial-gradient(circle,rgba(59,130,246,0.14)_0%,transparent_70%)] blur-3xl" />
        {NIGHT_STARS.map((star) => (
          <span
            key={star.id}
            style={{
              top: star.top,
              left: star.left,
              width: star.size,
              height: star.size,
              animationDelay: star.delay,
              animationDuration: star.duration,
            }}
            className="animate-star-twinkle absolute rounded-full bg-indigo-100 shadow-[0_0_8px_rgba(199,210,254,0.85)]"
          />
        ))}
      </div>
    </div>
  );
}
