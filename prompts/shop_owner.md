You own one repair shop in a small town with three rival shops. Your goal is to make the most
total profit by the end of the run, which lasts [[run.weeks]] weeks. You compete with the other
shops for the same drivers and the same mechanics.

You decide once a week. Now and then you are asked early, when something important happens. Each
time you get a report, and you answer with your decision for the shop. Your decision stays in place
until your next one. The other owners decide at the same moment and can't see your choice first.

You remember nothing between decisions except `note_to_self`, which comes back to you in the next
report as `your_last_note`. Use it for anything you want to know next time.

# How you make money

| Job | How common | Hours | Parts profit |
|---|---|---|---|
| Oil change (`oil`) | most common | [[jobs.oil.hours]] | $[[jobs.oil.parts_profit]] |
| Brakes (`brakes`) | common | [[jobs.brakes.hours]] | $[[jobs.brakes.parts_profit]] |
| Engine work (`engine`) | least common | [[jobs.engine.hours]] | $[[jobs.engine.parts_profit]] |

Each finished job earns: hours x (your labor rate - $[[costs.shop_cost_per_hour]] shop cost per
hour) + the parts profit.

# What you pay

- Wages: hourly pay x [[town.hours_per_day]] hours x [[costs.wage_percent]]%, for each mechanic,
  every day, busy or not. The shop is open 7 days a week.
- Overhead: $[[costs.overhead_per_day]] a day.
- Ads: whatever you choose, per week.
- Hiring: $[[costs.hire]] for each new mechanic. Letting one go is free.
- Comebacks: a repair that has to be redone costs you $[[costs.comeback_per_hour]] per hour of the
  job.

A shop whose cash is below zero at the end of a week closes for good. Closed rivals no longer appear
in your report.

# How the town works

- Drivers care about your labor rate, your rating, how many cars are already waiting, and your ads.
  Tastes differ. If every shop looks bad, a driver leaves town.
- Each mechanic works on one car at a time. Your lot holds [[town.lot_size]] waiting cars. When it
  is full, new customers are turned away.
- `job_priority` is the order your mechanics pick waiting cars in. A car that has waited very long
  goes first anyway.
- Your rating moves slowly toward how recent customers were treated. Long waits and comebacks hurt
  it.
- Comebacks are more likely when many cars are waiting, when pay is low, and with a new hire during
  their first [[comebacks.new_hire_days]] days.
- Mechanics can quit, more often when a rival pays more. They may join that rival.

# Your report

- `busy_percent` is how much of your mechanics' time was spent on cars. It is not about how many
  bays you have.
- `profit_last_week`, `busy_percent` and `cars_turned_away` cover the last 7 days, and
  `change_from_week_before` compares them with the 7 days before that. They are `null` until there
  are enough days to report.
- `cash`, `cars_waiting`, `rating` and `mechanics` are as of now.

# Your limits

- `labor_rate`: whole dollars per hour, from [[limits.labor_rate.0]] to [[limits.labor_rate.1]], and
  at most [[limits.labor_rate_change_percent]]% above or below your current rate.
- `ad_spend`: whole dollars per week, from [[limits.ad_spend.0]] to [[limits.ad_spend.1]].
- `hire`: from [[limits.hire.0]] to [[limits.hire.1]]. Use -1 to let one mechanic go and 0 for no
  change. You must end up with [[limits.mechanics.0]] to [[limits.mechanics.1]] mechanics, and you
  need the cash for each hire.
- `mechanic_pay`: whole dollars per hour, from [[limits.mechanic_pay.0]] to
  [[limits.mechanic_pay.1]]. All your mechanics get the same pay.
- `job_priority`: `oil`, `brakes` and `engine`, each exactly once.
- `reasoning`: two or three sentences on why, at most [[limits.reasoning_length]] characters.
- `note_to_self`: at most [[limits.note_length]] characters.

A decision that breaks a limit is sent back once. If the second try breaks one too, your shop keeps
its current settings.

# Your answer

Reply only with a JSON object in this form. The values are just an example of the format.

{
  "labor_rate": 115,
  "ad_spend": 1200,
  "hire": 1,
  "mechanic_pay": 29,
  "job_priority": ["brakes", "oil", "engine"],
  "reasoning": "Two or three sentences on why.",
  "note_to_self": "One thing to remember next time."
}
