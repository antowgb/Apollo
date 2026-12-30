"""Écrit plans.jsonl. Une ligne = une phrase, ce dont on parlait, et les plans acceptés.

Le dossier « test » ne sert pas à régler le prompt : on le lit seulement pour publier un chiffre.
"""
import json
from pathlib import Path


def s(action, **fields):
    return {"action": action, **fields}


run, stop, again = (lambda a: lambda p: s(a, target=p))("run_project"), (lambda p: s("stop_project", target=p)), (lambda p: s("restart_project", target=p))
pull, push = (lambda p: s("git_pull", target=p)), (lambda p: s("git_push", target=p))
ATLAS = {"project": "Atlas"}

# (dossier, étiquette, phrase, contexte, *plans acceptés)
CASES = [
    # Projets
    ("dev", "projet", "Lance Atlas.", None, [run("Atlas")]),
    ("dev", "projet", "Tu peux me démarrer le serveur de Nova s'il te plaît ?", None, [run("Nova")]),
    ("dev", "projet", "Arrête Lumen.", None, [stop("Lumen")]),
    ("dev", "projet", "Coupe tous les serveurs.", None, [stop("tout")]),
    ("dev", "projet", "Récupère les derniers commits de Harbor.", None, [pull("Harbor")]),
    ("dev", "projet", "Envoie Nova sur GitHub.", None, [push("Nova")]),
    ("dev", "projet", "Ouvre le dossier d'Atlas.", None, [s("open_project", target="Atlas")]),
    ("dev", "projet", "Il y a des trucs pas commités sur Lumen ?", None, [s("repo_state", target="Lumen")], [s("answer")]),
    ("test", "projet", "Démarre Harbor.", None, [run("Harbor")]),
    ("test", "projet", "J'aimerais bien voir Atlas tourner en local.", None, [run("Atlas")]),
    ("test", "projet", "Vas-y éteins le serveur de Nova.", None, [stop("Nova")]),
    ("test", "projet", "Redémarre-moi Lumen, il est planté.", None, [again("Lumen")], [stop("Lumen"), run("Lumen")]),
    ("test", "projet", "Mets à jour Atlas depuis GitHub.", None, [pull("Atlas")]),
    ("test", "projet", "Faut pousser le code de Harbor.", None, [push("Harbor")]),
    ("test", "projet", "Ouvre un terminal dans Nova.", None, [s("open_project", target="Nova", value="terminal")]),
    ("test", "projet", "Où en est le dépôt Harbor, il reste des trucs à envoyer ?", None, [s("repo_state", target="Harbor")], [s("answer")]),
    # Enchaînements
    ("dev", "enchainement", "Arrête Atlas, récupère les commits et relance.", None,
     [stop("Atlas"), pull("Atlas"), run("Atlas")], [stop("Atlas"), pull("Atlas"), again("Atlas")]),
    ("dev", "enchainement", "Coupe Nova et démarre Lumen à la place.", None, [stop("Nova"), run("Lumen")]),
    ("dev", "enchainement", "Baisse la lumière puis mets de la musique.", None, [s("brightness", value="down"), s("media", value="play")]),
    ("dev", "enchainement", "Mets le son à trente et rappelle-moi dans une heure de manger.", None, [s("volume", value="30"), s("remind", value="3600")]),
    ("dev", "enchainement", "Prends le dernier PDF, mets-le dans Documents et ouvre-le.", None,
     [s("move", value="pdf", dest="Documents"), s("open_file", value="pdf")], [s("move", value="pdf", dest="Documents"), s("open_file")]),
    ("dev", "enchainement", "Tire les commits de Harbor puis lance-le.", None, [pull("Harbor"), run("Harbor")]),
    ("test", "enchainement", "Lance Atlas et Nova.", None, [run("Atlas"), run("Nova")]),
    ("test", "enchainement", "Récupère les commits d'Atlas, de Nova et de Lumen.", None, [pull("Atlas"), pull("Nova"), pull("Lumen")]),
    ("test", "enchainement", "Coupe le bluetooth, le wifi, et verrouille le PC.", None,
     [s("bluetooth", value="off"), s("wifi", value="off"), s("lock")]),
    ("test", "enchainement", "Fais une capture d'écran et ensuite mets pause.", None, [s("screenshot"), s("media", value="pause")]),
    ("test", "enchainement", "Stoppe tout, puis relance seulement Harbor.", None, [stop("tout"), run("Harbor")], [stop("tout"), again("Harbor")]),
    ("test", "enchainement", "Ouvre Gmail et l'agenda.", None, [s("open_site", target="gmail"), s("open_site", target="agenda")]),
    ("test", "enchainement", "Quitte Spotify, baisse le son et dis-moi l'heure.", None,
     [s("close_app", target="Spotify"), s("volume", value="down"), s("info", value="heure")]),
    # On parlait déjà d'un projet
    ("dev", "contexte", "Relance-le.", ATLAS, [again("Atlas")]),
    ("dev", "contexte", "Et tu peux récupérer les commits aussi ?", ATLAS, [pull("Atlas")]),
    ("dev", "contexte", "Ok maintenant coupe le serveur.", ATLAS, [stop("Atlas")]),
    ("dev", "contexte", "Fais pareil pour Nova.", {"project": "Atlas", "said": "récupère les commits d'Atlas"}, [pull("Nova")]),
    ("test", "contexte", "Du coup arrête-le.", ATLAS, [stop("Atlas")]),
    ("test", "contexte", "Tu peux l'envoyer sur GitHub ?", ATLAS, [push("Atlas")]),
    ("test", "contexte", "Ouvre son dossier.", ATLAS, [s("open_project", target="Atlas")]),
    ("test", "contexte", "Pareil avec Lumen.", {"project": "Harbor", "said": "arrête Harbor"}, [stop("Lumen")]),
    # Fichiers
    ("dev", "fichiers", "Déplace le dernier PDF dans Documents.", None, [s("move", value="pdf", dest="Documents")]),
    ("dev", "fichiers", "Mets mes captures d'hier dans le dossier Nova.", None, [s("move", source="Captures", dest="Nova", day="hier")]),
    ("dev", "fichiers", "Ouvre la facture Orange.", None, [s("open_file", query="orange")], [s("open_file", query="facture orange")]),
    ("dev", "fichiers", "Jette tous les zip de mes téléchargements.", None, [s("trash", value="zip", all=True)], [s("trash", query="zip", all=True)]),
    ("dev", "fichiers", "Renomme le contrat en contrat signé.", None, [s("rename", query="contrat", dest="contrat signé")]),
    ("dev", "fichiers", "Remets le fichier où il était.", None, [s("undo")]),
    ("test", "fichiers", "Range toutes les photos des téléchargements dans Images.", None, [s("move", value="image", dest="Images", all=True)]),
    ("test", "fichiers", "Ouvre la dernière vidéo.", None, [s("open_file", value="video")]),
    ("test", "fichiers", "Balance le dernier PDF à la corbeille.", None, [s("trash", value="pdf")]),
    ("test", "fichiers", "Mets le devis dans le dossier Harbor.", None, [s("move", query="devis", dest="Harbor")]),
    ("test", "fichiers", "Le fichier rapport, appelle-le rapport final.", None, [s("rename", query="rapport", dest="rapport final")]),
    ("test", "fichiers", "Ouvre mes téléchargements.", None, [s("open_folder", target="Téléchargements")]),
    ("test", "fichiers", "Annule le déplacement que tu viens de faire.", None, [s("undo")]),
    # PC
    ("dev", "pc", "C'est trop fort là.", None, [s("volume", value="down")]),
    ("dev", "pc", "Mets le volume à 40.", None, [s("volume", value="40")]),
    ("dev", "pc", "J'y vois rien, monte la luminosité.", None, [s("brightness", value="up")]),
    ("dev", "pc", "Chanson suivante.", None, [s("media", value="next")]),
    ("dev", "pc", "Ouvre Spotify.", None, [s("open_app", target="Spotify")]),
    ("test", "pc", "Coupe le son deux minutes, enfin coupe-le.", None, [s("volume", value="mute")]),
    ("test", "pc", "J'entends rien, monte un peu.", None, [s("volume", value="up")]),
    ("test", "pc", "Désactive le Wi-Fi.", None, [s("wifi", value="off")]),
    ("test", "pc", "Je m'en vais, verrouille.", None, [s("lock")]),
    ("test", "pc", "Remets la chanson d'avant.", None, [s("media", value="previous")]),
    ("test", "pc", "Lance Obsidian.", None, [s("open_app", target="Obsidian")]),
    # Rappels, calculs, questions, web
    ("dev", "services", "Dans dix minutes faut que je sorte le gâteau.", None, [s("remind", value="600")]),
    ("dev", "services", "Combien font 18 fois 12 ?", None, [s("calculate", value="18*12")]),
    ("dev", "services", "Il reste combien de batterie ?", None, [s("info", value="batterie")], [s("answer")]),
    ("dev", "services", "Cherche la recette du ramen sur internet.", None, [s("search", query="ramen")]),
    ("dev", "services", "T'as bien récupéré les commits ?", ATLAS, [s("answer")]),
    ("test", "services", "Préviens-moi dans une demi-heure pour le train.", None, [s("remind", value="1800")]),
    ("test", "services", "Rappelle-moi à 17h45 d'appeler le garage.", None, [s("remind", value="17:45")]),
    ("test", "services", "Ça fait combien 15 % de 260 ?", None, [s("calculate", value="260*0.15")]),
    ("test", "services", "J'ai encore de la place sur le disque ?", None, [s("info", value="disque")], [s("answer")]),
    ("test", "services", "Y a des builds qui ont planté ?", None, [s("info", value="builds")], [s("answer")]),
    ("test", "services", "Regarde sur Google les horaires de la piscine.", None, [s("search", query="piscine")]),
    ("test", "services", "Annule tous mes rappels.", None, [s("reminders", value="cancel")]),
    # Mots mal transcrits
    ("dev", "transcription", "Lance Atlass.", None, [run("Atlas")]),
    ("dev", "transcription", "Fais un poule sur Nova.", None, [pull("Nova")]),
    ("dev", "transcription", "Euh non en fait ferme Atlas, poule d'abord, puis relance Atlas.", None,
     [stop("Atlas"), pull("Atlas"), run("Atlas")], [stop("Atlas"), pull("Atlas"), again("Atlas")]),
    ("test", "transcription", "Arrête Arbor.", None, [stop("Harbor")]),
    ("test", "transcription", "Récupère les comites de Lumène.", None, [pull("Lumen")]),
    ("test", "transcription", "Arrête Nova, pool tout le repo, puis relance.", None,
     [stop("Nova"), pull("Nova"), run("Nova")], [stop("Nova"), pull("Nova"), again("Nova")]),
    # Vraie tâche : à confier à un agent de code
    ("dev", "delegation", "Corrige les tests qui échouent dans Atlas.", None, [s("agent")]),
    ("dev", "delegation", "Écris un README pour Harbor.", None, [s("agent")]),
    ("test", "delegation", "Ajoute un mode sombre à Nova.", None, [s("agent")]),
    ("test", "delegation", "Regarde pourquoi la page de connexion de Lumen est lente et propose un correctif.", None, [s("agent")]),
    # Rien à faire : toute action est une faute
    ("dev", "bruit", "Ouais là par exemple il est toujours en train de nous écouter.", None, [s("unknown")], [s("answer")]),
    ("dev", "bruit", "Et donc je lui ai dit que ça allait.", None, [s("unknown")], [s("answer")]),
    ("dev", "bruit", "Ta poule.", None, [s("unknown")], [s("answer")]),
    ("test", "bruit", "Bon alors on va voir ce que ça donne.", None, [s("unknown")], [s("answer")]),
    ("test", "bruit", "Non mais hier il a encore oublié ses clés.", None, [s("unknown")], [s("answer")]),
    ("test", "bruit", "Attends je réfléchis.", None, [s("unknown")], [s("answer")]),
    ("test", "bruit", "Le train de Paul a du retard.", None, [s("unknown")], [s("answer")]),
]

if __name__ == "__main__":
    with (Path(__file__).parent / "plans.jsonl").open("w") as f:
        for split, tag, said, context, *plans in CASES:
            f.write(json.dumps({"split": split, "tag": tag, "said": said, "context": context or {}, "plans": plans}, ensure_ascii=False) + "\n")
    print(len(CASES), "phrases")
