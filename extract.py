import json
import os
import re
from typing import List, Dict, Any

class BrandExtractor:
    def __init__(self, brands_filepath: str):
        """
        Initializes the extractor by building a flattened, language-agnostic 
        Trie/Dictionary mapping every known alias to its canonical brand.
        """
        self.alias_to_canonical = {}
        self.ambiguous_brands = {"always", "simple", "clear", "dove"}
        
        self._load_and_flatten_brands(brands_filepath)
        
        # Sort aliases by length descending to match longest phrases first 
        # (e.g., "Head & Shoulders" matched before "Head")
        self.sorted_aliases = sorted(self.alias_to_canonical.keys(), key=len, reverse=True)

    def _load_and_flatten_brands(self, filepath: str):
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
            
            # Map Target Brand
            target_canon = data["target_brand"]["canonical"]
            for alias in data["target_brand"]["aliases"]:
                self.alias_to_canonical[alias.strip().lower()] = target_canon
                
            # Map Competitors
            for comp in data["competitors"]:
                comp_canon = comp["canonical"]
                for alias in comp["aliases"]:
                    self.alias_to_canonical[alias.strip().lower()] = comp_canon

    def _is_valid_context(self, surface: str, canonical: str, text: str, start: int) -> bool:
        """
        Applies heuristics to disambiguate common English words.
        In a production environment, this function would pass the surrounding 
        10 words to a lightweight NER model (e.g., spaCy) or an LLM.
        """
        if canonical.lower() not in self.ambiguous_brands:
            return True # Not an ambiguous brand, auto-approve

        # Rule 1: If the matched text is entirely lowercase, it's highly likely a common word.
        if surface.islower():
            return False
            
        # Rule 2: If capitalized, check if it's at the beginning of a sentence.
        # "Always read the label" -> "Always" is capitalized but is a common word.
        is_start_of_sentence = (start == 0 or text[start-2:start] == ". ")
        if is_start_of_sentence:
            # Fallback heuristic for demonstration: check proximity to industry keywords
            industry_keywords = ["shampoo", "conditioner", "hair", "frizz", "sulfate", "drugstore"]
            surrounding_context = text[max(0, start-30):min(len(text), start+50)].lower()
            return any(kw in surrounding_context for kw in industry_keywords)
            
        return True # Capitalized mid-sentence usually indicates a proper noun/brand.

    def extract(self, text: str) -> List[Dict[str, Any]]:
        mentions = []
        text_lower = text.lower()
        matched_intervals = []

        for alias in self.sorted_aliases:
            # Use negative lookbehind/lookahead for word boundaries. 
            # re.UNICODE ensures Arabic characters are respected.
            pattern = r'(?<!\w)' + re.escape(alias) + r'(?!\w)'
            
            for match in re.finditer(pattern, text_lower, re.UNICODE):
                start, end = match.start(), match.end()
                
                # Prevent overlapping matches (e.g., matching "Head" inside "Head & Shoulders")
                overlap = any(s <= start < e or s < end <= e for s, e in matched_intervals)
                if overlap:
                    continue

                surface = text[start:end]
                canonical = self.alias_to_canonical[alias]

                # Stage 2: Contextual Disambiguation
                if self._is_valid_context(surface, canonical, text, start):
                    mentions.append({
                        "canonical": canonical,
                        "surface": surface,
                        "start": start,
                        "end": end
                    })
                    matched_intervals.append((start, end))

        # Sort chronologically by appearance in text
        return sorted(mentions, key=lambda x: x["start"])

# --- Execution ---
if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = os.path.join(BASE_DIR, "data")
    OUT_DIR = os.path.join(BASE_DIR, "out")

    extractor = BrandExtractor(os.path.join(DATA_DIR, "brands.json"))
    
    with open(os.path.join(DATA_DIR, "responses.json"), 'r', encoding='utf-8') as f:
        data = json.load(f)
        
    results = {}
    for resp in data["responses"]:
        extracted = extractor.extract(resp["response_text"])
        results[resp["id"]] = extracted
        
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "output_extractions.json"), "w", encoding="utf-8") as out:
        json.dump(results, out, ensure_ascii=False, indent=4)