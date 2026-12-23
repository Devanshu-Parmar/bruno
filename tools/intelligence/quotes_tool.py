"""
BRUNO — Quotes, Jokes & Fun Facts Tool
All local, no API needed. Massive collection.
"""

import random
from typing import Dict, Any

from tools.base_tool import BaseTool


JOKES = [
    # Programming
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "There are only 10 types of people in the world: those who understand binary and those who don't.",
    "A SQL query walks into a bar, sees two tables, and asks: 'Can I join you?'",
    "Why was the JavaScript developer sad? Because he didn't Node how to Express himself.",
    "What's a computer's favorite snack? Microchips.",
    "Why do Java developers wear glasses? Because they can't C#.",
    "I would tell you a UDP joke, but you might not get it.",
    "There's no place like 127.0.0.1.",
    "Algorithm: a word used by programmers when they don't want to explain what they did.",
    "A programmer's wife tells him: 'Go to the store and buy a loaf of bread. If they have eggs, buy a dozen.' He comes home with 12 loaves.",
    "Why did the developer go broke? Because he used up all his cache.",
    "What's a programmer's favorite hangout? Foo Bar.",
    "How many programmers does it take to change a light bulb? None, that's a hardware problem.",
    "!false — it's funny because it's true.",
    "Why did the functions stop calling each other? Because they got into too many arguments.",
    "I've got a really good UDP joke to tell you, but I don't know if you'll get it.",
    "A QA engineer walks into a bar. Orders 1 beer. Orders 0 beers. Orders 99999 beers. Orders -1 beers. Orders a lizard. Orders NULL beers.",
    "Git commit -m 'fixed bug' — narrator: he did not fix the bug.",
    "Debugging: being the detective in a crime movie where you're also the murderer.",
    "It works on my machine! Then we'll ship your machine.",

    # General
    "I told my wife she was drawing her eyebrows too high. She looked surprised.",
    "I used to hate facial hair, but then it grew on me.",
    "What do you call a fake noodle? An impasta.",
    "I'm reading a book about anti-gravity. It's impossible to put down.",
    "Did you hear about the mathematician who's afraid of negative numbers? He'll stop at nothing to avoid them.",
    "Why don't scientists trust atoms? Because they make up everything.",
    "I told my computer I needed a break. Now it won't stop sending me vacation ads.",
    "What did the ocean say to the beach? Nothing, it just waved.",
    "Why don't eggs tell jokes? They'd crack each other up.",
    "I asked the librarian if they had books on paranoia. She whispered, 'They're right behind you!'",
    "What do you call a bear with no teeth? A gummy bear.",
    "Why did the scarecrow win an award? Because he was outstanding in his field.",
    "I'm on a seafood diet. I see food and I eat it.",
    "What do you call a lazy kangaroo? A pouch potato.",
    "Why did the bicycle fall over? It was two-tired.",
    "What's the best thing about Switzerland? I don't know, but the flag is a big plus.",
    "I would avoid the sushi if I were you. It's a little fishy.",
    "What did one wall say to the other wall? I'll meet you at the corner.",
    "Why can't you give Elsa a balloon? Because she will let it go.",
    "I once got fired from a calendar factory. All I did was take a day off.",
]

FUN_FACTS = [
    # Science
    "Honey never spoils. Archaeologists have found 3000-year-old honey in Egyptian tombs that's still edible.",
    "Octopuses have three hearts, nine brains, and blue blood.",
    "A day on Venus is longer than a year on Venus.",
    "The total weight of all ants on Earth is greater than the total weight of all humans.",
    "There are more possible iterations of a game of chess than atoms in the observable universe.",
    "Neutron stars are so dense that a teaspoon would weigh about 6 billion tons.",
    "Water can boil and freeze at the same time — it's called the triple point.",
    "A photon can take 40,000 years to travel from the core of the sun to its surface, but only 8 minutes from the surface to Earth.",
    "If you could fold a piece of paper 42 times, it would reach the moon.",
    "Your body contains about 37.2 trillion cells.",
    "Lightning strikes the Earth about 8 million times per day.",
    "Sound travels about 4 times faster through water than through air.",
    "A single bolt of lightning contains enough energy to toast 100,000 slices of bread.",
    "The human brain uses about 20% of the body's total energy despite being only 2% of body weight.",
    "DNA in all your cells would stretch from Earth to Pluto and back — 17 times.",

    # Nature
    "A group of flamingos is called a 'flamboyance'.",
    "Bananas are berries, but strawberries aren't.",
    "A single cloud can weigh more than 1 million pounds.",
    "Cows have best friends and get stressed when separated.",
    "Sea otters hold hands while sleeping so they don't drift apart.",
    "A shrimp's heart is in its head.",
    "Dolphins sleep with one eye open.",
    "Sloths can hold their breath longer than dolphins — up to 40 minutes.",
    "Butterflies taste with their feet.",
    "A group of porcupines is called a 'prickle'.",

    # History & Culture
    "The shortest war in history lasted 38 minutes — between Britain and Zanzibar in 1896.",
    "The inventor of the Pringles can is buried in one.",
    "The first computer programmer was Ada Lovelace, in the 1840s.",
    "Cleopatra lived closer in time to the Moon landing than to the construction of the Great Pyramid.",
    "Oxford University is older than the Aztec Empire.",
    "The first alarm clock could only ring at 4 AM.",
    "Nintendo was founded in 1889 — they originally made playing cards.",
    "The Eiffel Tower was supposed to be temporary and was nearly torn down in 1909.",
    "The first email was sent in 1971 by Ray Tomlinson to himself.",
    "Coca-Cola was originally green.",

    # Tech
    "The first computer virus was created in 1983 and was called 'Elk Cloner'.",
    "Google's first tweet was 'I'm feeling lucky' in binary.",
    "The average person spends about 6 months of their lifetime waiting for red lights.",
    "More people have cell phones than toilets worldwide.",
    "The first iPhone had only 2G connectivity.",
    "YouTube's first video was uploaded on April 23, 2005, titled 'Me at the zoo'.",
    "The QWERTY keyboard was designed to slow typists down to prevent jamming on typewriters.",
    "About 90% of the world's data was generated in the last two years.",
    "The first website is still online: info.cern.ch.",
    "Amazon started as an online bookstore in Jeff Bezos's garage.",
]

MOTIVATIONAL = [
    # Classic
    "The only way to do great work is to love what you do. — Steve Jobs",
    "It does not matter how slowly you go as long as you do not stop. — Confucius",
    "Success is not final, failure is not fatal: it is the courage to continue that counts. — Winston Churchill",
    "The best time to plant a tree was 20 years ago. The second best time is now. — Chinese Proverb",
    "Believe you can and you're halfway there. — Theodore Roosevelt",
    "Your time is limited, don't waste it living someone else's life. — Steve Jobs",
    "The future belongs to those who believe in the beauty of their dreams. — Eleanor Roosevelt",
    "In the middle of difficulty lies opportunity. — Albert Einstein",
    "The only impossible journey is the one you never begin. — Tony Robbins",
    "Stay hungry, stay foolish. — Steve Jobs",

    # Modern
    "Done is better than perfect. — Sheryl Sandberg",
    "The best way to predict the future is to create it. — Peter Drucker",
    "If you're going through hell, keep going. — Winston Churchill",
    "What you do today can improve all your tomorrows. — Ralph Marston",
    "Dream big. Start small. Act now. — Robin Sharma",
    "You don't have to be great to start, but you have to start to be great. — Zig Ziglar",
    "Everything you've ever wanted is on the other side of fear. — George Addair",
    "The secret of getting ahead is getting started. — Mark Twain",
    "I have not failed. I've just found 10,000 ways that won't work. — Thomas Edison",
    "Be yourself; everyone else is already taken. — Oscar Wilde",
    "Hard work beats talent when talent doesn't work hard. — Tim Notke",
    "You miss 100% of the shots you don't take. — Wayne Gretzky",
    "It always seems impossible until it's done. — Nelson Mandela",
    "The man who moves a mountain begins by carrying away small stones. — Confucius",
    "Don't watch the clock; do what it does. Keep going. — Sam Levenson",

    # Hustle & Growth
    "Success usually comes to those who are too busy to be looking for it. — Henry David Thoreau",
    "The harder you work for something, the greater you'll feel when you achieve it.",
    "Push yourself, because no one else is going to do it for you.",
    "Great things never come from comfort zones.",
    "Don't stop when you're tired. Stop when you're done.",
    "Wake up with determination. Go to bed with satisfaction.",
    "Little things make big days.",
    "It's going to be hard, but hard does not mean impossible.",
    "The only limit to our realization of tomorrow is our doubts of today. — Franklin D. Roosevelt",
    "Work hard in silence, let your success be the noise. — Frank Ocean",
]

ROASTS = [
    "You're like a cloud. When you disappear, it's a beautiful day.",
    "I'd explain it to you, but I left my crayons at home.",
    "You bring everyone so much joy... when you leave.",
    "If you were any more basic, you'd be a pH 14 solution.",
    "You're the reason God created the middle finger.",
    "I'd agree with you, but then we'd both be wrong.",
    "You're not stupid; you just have bad luck thinking.",
    "If brains were dynamite, you wouldn't have enough to blow your nose.",
    "You're proof that even evolution makes mistakes.",
    "I'm not insulting you, I'm describing you.",
]

RIDDLES = [
    {"question": "I speak without a mouth and hear without ears. I have no body, but I come alive with wind. What am I?", "answer": "An echo"},
    {"question": "The more you take, the more you leave behind. What are they?", "answer": "Footsteps"},
    {"question": "I have cities, but no houses live there. I have mountains, but no trees grow there. I have water, but no fish swim there. What am I?", "answer": "A map"},
    {"question": "What has keys but no locks, space but no room, and you can enter but can't go inside?", "answer": "A keyboard"},
    {"question": "I'm not alive, but I grow; I don't have lungs, but I need air; I don't have a mouth, but water kills me. What am I?", "answer": "Fire"},
    {"question": "What gets wetter the more it dries?", "answer": "A towel"},
    {"question": "What can travel around the world while staying in a corner?", "answer": "A stamp"},
    {"question": "What has a head and a tail but no body?", "answer": "A coin"},
    {"question": "The person who makes it, sells it. The person who buys it never uses it. The person who uses it never knows they're using it. What is it?", "answer": "A coffin"},
    {"question": "What runs but never walks, has a mouth but never talks?", "answer": "A river"},
]

WOULD_YOU_RATHER = [
    "Would you rather be able to fly or be invisible?",
    "Would you rather have unlimited money or unlimited knowledge?",
    "Would you rather live in the past or the future?",
    "Would you rather be the funniest person in the room or the smartest?",
    "Would you rather never use social media again or never watch TV/movies again?",
    "Would you rather have the ability to read minds or see the future?",
    "Would you rather live without music or without movies?",
    "Would you rather be famous but hated or unknown but loved?",
    "Would you rather always be 10 minutes late or always be 20 minutes early?",
    "Would you rather have the ability to speak every language or play every instrument?",
]

TONGUE_TWISTERS = [
    "She sells seashells by the seashore.",
    "Peter Piper picked a peck of pickled peppers.",
    "How much wood would a woodchuck chuck if a woodchuck could chuck wood?",
    "Red lorry, yellow lorry, red lorry, yellow lorry.",
    "Unique New York, unique New York, you know you need unique New York.",
    "Toy boat, toy boat, toy boat. (Try saying it fast!)",
    "Six slippery snails slid slowly seaward.",
    "I scream, you scream, we all scream for ice cream.",
    "A proper copper coffee pot.",
    "Betty Botter bought some butter, but she said the butter's bitter.",
]


class QuotesTool(BaseTool):
    name = "quotes"
    description = "Tell jokes, share fun facts, motivational quotes, riddles, roasts, tongue twisters, and more."
    category = "intelligence"
    actions = {
        "joke": "Tell a random joke",
        "fun_fact": "Share a random fun fact",
        "motivation": "Share a motivational quote",
        "quote": "Share any random quote or fact",
        "get_quote": "Generic entry point for any fun content",
        "roast": "Give a funny roast/insult",
        "riddle": "Ask a riddle",
        "would_you_rather": "Ask a 'Would You Rather' question",
        "tongue_twister": "Share a tongue twister",
        "inspire_me": "Give motivation based on a topic",
    }

    def joke(self, **kwargs) -> Dict[str, Any]:
        """Tell a random joke."""
        j = random.choice(JOKES)
        return {"type": "joke", "content": j, "formatted": f"😄 {j}"}

    def fun_fact(self, **kwargs) -> Dict[str, Any]:
        """Share a random fun fact."""
        f = random.choice(FUN_FACTS)
        return {"type": "fun_fact", "content": f, "formatted": f"🧠 Fun fact: {f}"}

    def motivation(self, **kwargs) -> Dict[str, Any]:
        """Share a motivational quote."""
        m = random.choice(MOTIVATIONAL)
        return {"type": "motivation", "content": m, "formatted": f"💪 {m}"}

    def quote(self, **kwargs) -> Dict[str, Any]:
        """Share any random content."""
        category = random.choice(["joke", "fun_fact", "motivation"])
        return getattr(self, category)()

    def get_quote(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Smart entry point — detects what type of content user wants."""
        q = query.lower()
        if any(w in q for w in ["joke", "funny", "laugh", "humor", "humour"]):
            return self.joke()
        elif any(w in q for w in ["fact", "trivia", "know", "interesting"]):
            return self.fun_fact()
        elif any(w in q for w in ["motivat", "inspir", "encourage", "uplift"]):
            return self.motivation()
        elif any(w in q for w in ["roast", "insult", "burn", "savage"]):
            return self.roast()
        elif any(w in q for w in ["riddle", "puzzle", "brain teaser"]):
            return self.riddle()
        elif any(w in q for w in ["would you rather", "wyr", "rather"]):
            return self.would_you_rather()
        elif any(w in q for w in ["tongue twister", "twister"]):
            return self.tongue_twister()
        return self.quote()

    def roast(self, **kwargs) -> Dict[str, Any]:
        """Give a funny roast."""
        r = random.choice(ROASTS)
        return {"type": "roast", "content": r, "formatted": f"🔥 {r}"}

    def riddle(self, **kwargs) -> Dict[str, Any]:
        """Ask a riddle."""
        r = random.choice(RIDDLES)
        return {
            "type": "riddle",
            "question": r["question"],
            "answer": r["answer"],
            "formatted": f"🤔 Riddle: {r['question']}\n\n(Think about it... say 'answer' when you're ready!)\n\n||Answer: {r['answer']}||",
        }

    def would_you_rather(self, **kwargs) -> Dict[str, Any]:
        """Ask a Would You Rather question."""
        w = random.choice(WOULD_YOU_RATHER)
        return {"type": "would_you_rather", "content": w, "formatted": f"🤷 {w}"}

    def tongue_twister(self, **kwargs) -> Dict[str, Any]:
        """Share a tongue twister."""
        t = random.choice(TONGUE_TWISTERS)
        return {"type": "tongue_twister", "content": t, "formatted": f"👅 Try saying this fast: {t}"}

    def inspire_me(self, query: str = "", topic: str = "", **kwargs) -> Dict[str, Any]:
        """Give motivation — tries to match topic."""
        t = (topic or query).lower()

        # Filter quotes by keyword if possible
        matches = [m for m in MOTIVATIONAL if t and any(word in m.lower() for word in t.split())]

        if matches:
            m = random.choice(matches)
        else:
            m = random.choice(MOTIVATIONAL)

        return {"type": "motivation", "content": m, "formatted": f"✨ {m}"}