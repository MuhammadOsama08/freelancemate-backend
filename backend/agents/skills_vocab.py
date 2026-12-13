"""Canonical skill vocabulary with aliases, used for heuristic extraction and matching."""
import re

SKILLS: dict[str, list[str]] = {
    "Python": ["python", "django", "flask", "fastapi"],
    "JavaScript": ["javascript", "js", "ecmascript", "node", "node.js", "nodejs"],
    "TypeScript": ["typescript", "ts"],
    "React": ["react", "react.js", "reactjs", "next.js", "nextjs"],
    "Vue": ["vue", "vue.js", "vuejs", "nuxt"],
    "Angular": ["angular"],
    "HTML/CSS": ["html", "css", "html5", "css3", "sass", "tailwind", "bootstrap"],
    "PHP": ["php", "laravel", "wordpress"],
    "WordPress": ["wordpress", "woocommerce"],
    "Java": ["java", "spring", "spring boot"],
    "C#": ["c#", ".net", "asp.net", "dotnet"],
    "C++": ["c++"],
    "Go": ["golang"],
    "Rust": ["rust"],
    "SQL": ["sql", "mysql", "postgresql", "postgres", "sqlite", "database"],
    "MongoDB": ["mongodb", "nosql"],
    "React Native": ["react native", "react-native"],
    "Flutter": ["flutter", "dart"],
    "Mobile Development": ["android", "ios", "mobile app", "swift", "kotlin"],
    "REST APIs": ["rest", "restful", "api", "apis", "graphql", "web services"],
    "Machine Learning": ["machine learning", "ml", "deep learning", "tensorflow", "pytorch", "scikit-learn"],
    "AI / LLMs": ["llm", "llms", "openai", "chatgpt", "langchain", "langgraph", "generative ai", "gpt", "ai agent", "ai agents", "chatbot"],
    "Data Analysis": ["data analysis", "pandas", "numpy", "excel", "data analyst", "power bi", "tableau"],
    "Web Scraping": ["scraping", "web scraping", "scraper", "selenium", "beautifulsoup", "puppeteer"],
    "DevOps": ["docker", "kubernetes", "ci/cd", "aws", "azure", "gcp", "devops", "linux"],
    "Git": ["git", "github", "gitlab"],
    "UI/UX Design": ["ui/ux", "ux", "ui design", "figma", "wireframe", "prototype", "adobe xd"],
    "Graphic Design": ["photoshop", "illustrator", "logo", "graphic design", "branding", "canva"],
    "Video Editing": ["video editing", "premiere", "after effects", "motion graphics", "davinci"],
    "Content Writing": ["content writing", "copywriting", "blog", "article writing", "seo writing", "copywriter"],
    "SEO": ["seo", "search engine optimization"],
    "Digital Marketing": ["digital marketing", "social media", "facebook ads", "google ads", "ppc", "email marketing"],
    "Translation": ["translation", "translator", "proofreading"],
    "Chrome Extensions": ["chrome extension", "browser extension", "manifest v3"],
    "Testing / QA": ["testing", "qa", "pytest", "unit test", "selenium", "cypress"],
    "Shopify": ["shopify", "ecommerce", "e-commerce"],
}


def _contains(text: str, term: str) -> bool:
    pattern = r"(?<![\w+#.])" + re.escape(term) + r"(?![\w+#])"
    return re.search(pattern, text, re.I) is not None


def extract_skills(text: str) -> list[str]:
    found = []
    for canon, aliases in SKILLS.items():
        if _contains(text, canon) or any(_contains(text, a) for a in aliases):
            found.append(canon)
    return found


def canonicalize(skill: str) -> str:
    """Map a user-entered skill onto a canonical name where possible."""
    s = skill.strip()
    for canon, aliases in SKILLS.items():
        if s.lower() == canon.lower() or s.lower() in aliases:
            return canon
    return s


def skill_aliases(skill: str) -> set[str]:
    canon = canonicalize(skill)
    return {canon.lower(), skill.strip().lower(), *[a for a in SKILLS.get(canon, [])]}
