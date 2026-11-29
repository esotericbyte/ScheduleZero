-- The church-bell rule of example_birds_whales_bells.yaml.
--
-- The church bell rings after the hour strike at nine, ten, eleven and noon on
-- Sundays, and after every hour strike from 08:00 to 18:00 on Christmas Day
-- and Easter Sunday.
--
-- A rule file is a Lua chunk that returns the rule function, so helpers can be
-- defined above it.

-- Easter Sunday in the Gregorian calendar, by the anonymous algorithm
-- (Meeus, Jones, Butcher).  Returns the month and the day.
local function easter(year)
  local a = year % 19
  local b, c = year // 100, year % 100
  local d, e = b // 4, b % 4
  local f = (b + 8) // 25
  local g = (b - f + 1) // 3
  local h = (19 * a + b - d - g + 15) % 30
  local i, k = c // 4, c % 4
  local l = (32 + 2 * e + 2 * i - h - k) % 7
  local m = (a + 11 * h + 22 * l) // 451
  local n = h + l - 7 * m + 114
  return n // 31, n % 31 + 1
end

return function(t)
  if t.event ~= "hour" then return end
  local easter_month, easter_day = easter(t.year)
  local feast = (t.month == 12 and t.day == 25) or (t.month == easter_month and t.day == easter_day)
  if feast and t.hour >= 8 and t.hour <= 18 then
    return {after = "church_bell"}
  end
  if t.weekday == 7 and t.hour >= 9 and t.hour <= 12 then
    return {after = "church_bell"}
  end
end
