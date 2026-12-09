import os
from typing import cast

import fs.errors
import ufoLib2
from fontTools.ufoLib import UFOReader

from fontGit.utils import GitCommitFS, RepoCache


class FontGit(ufoLib2.Font):
    """
    A subclass of ufoLib2.Font that integrates with Git repositories.

    This class extends ufoLib2.Font to enable opening and working with
    UFO fonts stored in Git repositories. It allows opening fonts at
    specific commits, accessing commit history, and diffing glyph
    information between commits.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Declared here for type checkers. open_at_commit sets these.
        self._commit_sha: str | None
        self._repo: RepoCache
        self._previousFont: FontGit

    @classmethod
    def open_at_commit(
        cls,
        path: str,
        commit_sha: str | None = None,
        lazy: bool = True,
        validate: bool = False,
    ) -> "FontGit":
        """
        Opens a FontGit instance of a UFO font at a specific Git commit.

        This class method allows opening a UFO font that is stored in a Git repository.
        It can open the font at a specific commit using the `commit_sha` parameter. If
        no `commit_sha` is provided, it defaults to opening the font at the current
        saved state (which can differ from the latest commit).

        Args:
            path (str): Path to the Git repository containing the UFO font.
            commit_sha (str, optional): The commit SHA to open the font at.
                Defaults to None, which means the current saved disk state.
            lazy (bool, optional): Whether to load the font lazily.
                Defaults to True.
            validate (bool, optional): Whether to validate the UFO font.
                Defaults to False.

        Returns:
            FontGit: A FontGit instance representing the UFO font at the
                specified commit.
        """
        if commit_sha is not None:
            reader = UFOReader(GitCommitFS(path, commit_sha), validate=validate)  # type: ignore[arg-type]
        else:
            # Just load the font normally from the disk, and not from the repo commits.
            # This is useful to compare the changes that are not commited yet.
            reader = UFOReader(path, validate=validate)
        # cls.read builds the instance through attrs, so the result arrives as Font.
        font = cast(FontGit, cls.read(reader, lazy=lazy))
        font._commit_sha = commit_sha
        font._repo = RepoCache(path)
        font._path = path
        if not lazy:
            reader.close()
        return font

    @property
    def commitHash(self):
        return self._commit_sha

    @property
    def repo(self):
        return self._repo

    def _fileChanges(self):
        return self._repo.get_changed_files_paths_by_commit_hash(self._commit_sha)

    def diffGlyphNames(self, layer_name=None):
        """
        Gets the names of added, removed, and modified glyphs.

        Compares the glyph names in the current commit to the previous
        commit to identify glyphs that have been added, removed, or
        modified.

        Args:
            layer_name (str, optional): The name of the layer to check.
                If None, the default layer is used. Defaults to None.

        Returns:
            dict: A dictionary with keys "added", "removed", and "modified",
                each containing a set of glyph names corresponding to the
                changes.
        """

        glyph_names = {}
        file_changes = self._fileChanges()
        if layer_name is None:
            layer = self.layers.defaultLayer
        else:
            layer = self.layers.get(layer_name, self.layers.defaultLayer)
            if layer is None or layer.name != layer_name:
                return glyph_names
        layer_path = self._layerPathInRepo(layer)
        glif_to_glyph_map = layer._glyphSet.getReverseContents()
        prev_glif_to_glyph_map = {}

        if file_changes["removed"]:
            prev_font = self.previousFont
            prev_layer = prev_font.layers.get(layer.name, prev_font.layers.defaultLayer)
            if prev_layer is not None:
                prev_glif_to_glyph_map = prev_layer._glyphSet.getReverseContents()

        for change_type in ["added", "removed", "modified"]:
            glif_paths = file_changes.get(change_type, [])
            glyph_map = glif_to_glyph_map
            if change_type == "removed":
                glyph_map = prev_glif_to_glyph_map
            for glif_path in glif_paths:
                if not glif_path.startswith(layer_path):
                    continue
                glif_file_name = os.path.basename(glif_path).lower()
                if glif_file_name in glyph_map:
                    glyph_name = glyph_map[glif_file_name]
                    glyph_names.setdefault(change_type, set()).add(glyph_name)

        return glyph_names

    def report(self, glyph_names=None):
        """
        Summarize the glyph changes of this commit in designer terms.

        Compares this font with the previous commit and reports the
        added, removed and modified glyphs.

        Args:
            glyph_names (list, optional): Only these glyphs are reported.
                Defaults to None, which reports every changed glyph.

        Returns:
            tuple: ("title", "description"), both strings.
            The title starts with "[glyphs]" when a glyph was added,
            removed or modified.
            More change types join that tag comma separated.
            The tag holds the change scope: glyphs, kerning, and so on.
            Then comes the font name from font info,
            with "-" and the style name.
            Missing parts are dropped.
            The description is empty when nothing changed.
            Example: "- added glyphs: C, D, E".
            Each change type is its own line.
        """
        diff = self.diffGlyphNames()
        if glyph_names is not None:
            selected = set(glyph_names)
            diff = {k: v & selected for k, v in diff.items()}
        clauses = []
        for change_type in ["added", "removed", "modified"]:
            glyph_names = diff.get(change_type)
            if glyph_names:
                names = ", ".join(sorted(glyph_names))
                clauses.append(f"- {change_type} glyphs: {names}")
        parts = []
        change_types = []
        if any(diff.values()):
            change_types.append("glyphs")
        if change_types:
            parts.append("[" + ", ".join(change_types) + "]")
        font_name = self.info.familyName or ""
        if not font_name and self._path:
            font_name = os.path.basename(
                os.path.normpath(str(self._path))
            ).removesuffix(".ufo")
        if self.info.styleName:
            font_name = f"{font_name}-{self.info.styleName}"
        parts.append(font_name)
        return " ".join(parts), "\n".join(clauses)

    def _layerPathInRepo(self, layer):
        """
        Returns the folder of the given layer as a repo-root-relative path,
        with a trailing separator. Example:
        "fonts/font_1.ufo/glyphs/"

        The glyph folder of a layer is reached through a filesystem object.
        That object reports its location in two different ways:
        - a real folder on disk, when the font is loaded without a commit hash
        - a repo-root-relative path, when the font is served from a commit
        """
        filesystem = layer._glyphSet.fs
        try:
            layer_path = filesystem.getsyspath("/")
        except fs.errors.NoSysPath:
            layer_path = filesystem._base_path
        return os.path.relpath(layer_path, self.repo.root) + "/"

    @property
    def previousFont(self):
        """
        Returns a FontGit instance of the font at the previous commit.

        This property retrieves and returns a FontGit object representing
        the font as it was in the commit immediately preceding the
        current commit.

        Returns:
            FontGit: A FontGit instance representing the font at the
                previous commit.
        """
        if not hasattr(self, "_previousFont"):
            prev_commit_index = 0
            commits = self._repo.commits
            if self._commit_sha is not None:
                prev_commit_index = commits.index(self._commit_sha) + 1
            prev_commit_sha = commits[prev_commit_index]
            self._previousFont = FontGit.open_at_commit(str(self.path), prev_commit_sha)
        return self._previousFont

    @property
    def commits(self):
        """Returns a list of all commit hashes for the repository."""
        return self._repo.commits

    @property
    def commitsMessages(self):
        """Returns a list of all commit messages for the repository."""
        messages = []
        for commit_hash in self.commits:
            commit_object = self._repo.get_commit_by_hash(commit_hash)
            messages.append(commit_object.message)
        return messages
