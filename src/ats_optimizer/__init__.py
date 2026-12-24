"""ATS optimizer: matching determinístico de keywords del perfil contra avisos."""

from src.ats_optimizer.matcher import coverage, find_keywords, merge_keywords

__all__ = ["find_keywords", "coverage", "merge_keywords"]
