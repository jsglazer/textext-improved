"""
This file is part of TexText, an extension for the vector
illustration program Inkscape.

Copyright (c) 2006-2025 TexText developers.

TexText is released under the 3-Clause BSD license. See
file LICENSE.txt or go to https://github.com/textext/textext
for full license details.

This is the GUI part of TexText, handling several more or less
sophisticated dialog windows depending on the installed tools.

It is used uniformly from base.py via the ask method of the
AskText class depending on the available GUI framework
(TkInter or GTK3).
"""

DEBUG = False
debug_text = r"""$
\left(
   \begin{array}{ccc}
     a_{11} & \cdots & a_{1n} \\
     \vdots & \ddots & \vdots \\
     a_{m1} & \cdots & a_{mn}
   \end{array}
\right)
$"""

WINDOW_TITLE = "Enter LaTeX Formula - TexText"

import os
import sys
import threading
import time
import warnings
import traceback
from .errors import TexTextCommandFailed
from textext.utility import CommandLimit, SuppressStream
from . import mathmode
from . import latex_completion
from . import macos_front


class AskText(object):
    """GUI for editing TexText objects"""

    ALIGNMENT_LABELS = ["top left", "top center", "top right",
                        "middle left", "middle center", "middle right",
                        "bottom left", "bottom center", "bottom right"]
    DEFAULT_WORDWRAP = True
    DEFAULT_SHOWLINENUMBERS = True
    DEFAULT_AUTOINDENT = True
    DEFAULT_INSERTSPACES = True
    DEFAULT_TABWIDTH = 4
    DEFAULT_FONTSIZE = 11
    DEFAULT_NEW_NODE_CONTENT = "Empty"
    DEFAULT_CLOSE_SHORTCUT = "Escape"
    DEFAULT_CONFIRM_CLOSE = True
    DEFAULT_PREVIEW_WHITE_BACKGROUND = False
    DEFAULT_LIVE_PREVIEW = True
    DEFAULT_AUTOCOMPLETE = True
    LIVE_PREVIEW_DELAY_MS = 600
    LIVE_PREVIEW_TIMEOUT_S = 60  # per command; the first lualatex run builds its font list
    LIVE_PREVIEW_PATIENCE_S = 15  # after this, new text ends a render that is still running
    FONT_SIZE = [11, 12, 14, 16]
    NEW_NODE_CONTENT = ["Empty", "InlineMath", "DisplayMath"]
    CLOSE_SHORTCUT = ["Escape", "CtrlQ", "None"]

    def __init__(self, version_str, text, preamble_file, global_scale_factor, current_scale_factor, current_alignment,
                 current_texcmd, tex_commands, gui_config):
        self.TEX_COMMANDS = tex_commands
        if len(text) > 0:
            self.text = text
        else:
            if DEBUG:
                self.text = debug_text
            else:
                self.text = ""

        self.textext_version = version_str
        self.callback = None
        self.global_scale_factor = global_scale_factor
        self.current_scale_factor = current_scale_factor
        self.current_alignment = current_alignment

        if current_texcmd in self.TEX_COMMANDS:
            self.current_texcmd = current_texcmd
        else:
            self.current_texcmd = self.TEX_COMMANDS[0]
        self.using_tex = self.current_texcmd != "typst"

        self.preamble_file = preamble_file

        # TexText < 1.10 did not use preamble files for typst and just stored
        # the default_packages.tex. Hence, we have to correct this here.
        if not self.using_tex and "default_packages.tex" in self.preamble_file:
            self.preamble_file = "default_preamble_typst.typ"

        if self.using_tex:
            self.latex_default_preamble_file = self.preamble_file
            self.typst_default_preamble_file = "default_preamble_typst.typ"
        else:
            self.latex_default_preamble_file = "default_packages.tex"
            self.typst_default_preamble_file = self.preamble_file

        self._preamble_widget = None
        self._scale = None
        self._gui_config = gui_config
        self._source_buffer = None
        self._ok_button = None
        self._cancel_button = None
        self._window = None
        # textext-improved: math mode of the node being edited; base.py sets it after construction
        self.current_math_mode = mathmode.DEFAULT_MATH_MODE
        # textext-improved: True while the node's code came from elsewhere and the user hasn't agreed to
        # compile it; base.py sets it after construction
        self.needs_approval = False

    APPROVAL_TITLE = "Compile this code?"
    APPROVAL_QUESTION = ("This node wasn't compiled by you on this computer, so its code may come from someone "
                         "else. LaTeX code can read files on your computer. Read it before you compile it.")

    def approve_compile(self):
        """Ask once before the code of a node from elsewhere is compiled. Returns True if it may be compiled."""
        if self.needs_approval and self._ask_approval():
            self.needs_approval = False
        return not self.needs_approval

    def _ask_approval(self):
        """Show APPROVAL_QUESTION; return True if the user agrees"""
        raise NotImplementedError()

    def ask(self, callback, preview_callback=None):
        """
        Present the GUI for entering LaTeX code and setting some options
        :param callback: A callback function (basically, what to do with the values from the GUI)
        :param preview_callback: A callback function to run to create a preview rendering
        """
        raise NotImplementedError()

    def show_error_dialog(self, title, message_text, exception):
        """
        Presents an error dialog

        :param parent: Parent window
        :param title: Error title text
        :param message_text: Message text to be displayed
        :param exception: Exception thrown
        """
        raise NotImplementedError()

    @staticmethod
    def cb_cancel(widget=None, data=None):
        """Callback for Cancel button"""
        raise NotImplementedError()

    def cb_ok(self, widget=None, data=None):
        """Callback for OK / Save button"""
        raise NotImplementedError()

    def scale_factor_after_loading(self):
        """
        The slider's initial scale factor:
         Either the previously saved value or the global scale factor or a default of 1.0 if the extension
         runs for the first time.

        :return: Initial scale factor for the slider
        """
        scale_factor = self.current_scale_factor
        if scale_factor is None:
            scale_factor = self.global_scale_factor
        if scale_factor is None:
            scale_factor = 1.0
        return scale_factor


def load_asktext_tk():
    """
    Returns a subclass of AskText that uses TK.

    May raise ImportError if TK is not installed.
    """
    if sys.version_info[0] == 3: # TK for Python 3 (if this fails, try Python 2 below)
        import tkinter as Tk
        from tkinter import messagebox as TkMsgBoxes
        from tkinter import filedialog as TkFileDialogs
    else: # TK for Python 2
        import Tkinter as Tk
        import tkMessageBox as TkMsgBoxes
        import tkFileDialog as TkFileDialogs

    class AskTextTK(AskText):
        """TK GUI for editing TexText objects"""

        def __init__(self, version_str, text, preamble_file, global_scale_factor, current_scale_factor, current_alignment,
                     current_texcmd, tex_commands, gui_config):
            super(AskTextTK, self).__init__(version_str, text, preamble_file, global_scale_factor, current_scale_factor,
                                            current_alignment, current_texcmd, tex_commands, gui_config)
            self._frame = None
            self._scale = None
            self._preamble = None
            self._askfilename_button = None

        @staticmethod
        def cb_cancel(widget=None, data=None):
            """Callback for Cancel button"""
            raise SystemExit(1)

        @staticmethod
        def validate_spinbox_input(d, i, P, s, S, v, V, W):
            """ Ensure that only floating point numbers are accepted as input of a Tk widget
                Inspired from:
                https://stackoverflow.com/questions/4140437/interactively-validating-entry-widget-content-in-tkinter

                S -> string coming from user, s -> current string in the box, P -> resulting string in the box
                d -> Command (insert = 1, delete = 0), i -> Index position of cursor
                Note: Selecting an entry and copying something from the clipboard is rejected by this method. Reason:
                Without validation Tk appends the content of the clipboard at the end of the selection leading to
                invalid content. So with or without this validation method you need to delete the content of the
                box before inserting the new stuff.
            """
            if S == '' or P == '':
                # Initialization of widget (S=='') and deletion of entry (P=='')
                valid = True
            else:
                # All other cases: Ensure that result is OK
                try:
                    float(P)
                    valid = True
                except ValueError:
                    valid = False
            return valid

        def ask(self, callback, preview_callback=None):
            self.callback = callback

            self._root = Tk.Tk()
            self._root.title("TexText {0}".format(self.textext_version))

            self._frame = Tk.Frame(self._root)
            self._frame.pack()

            # Frame box for preamble file
            box = Tk.Frame(self._frame, relief="groove", borderwidth=2)
            label = Tk.Label(box, text="Preamble file:")
            label.pack(pady=2, padx=5, anchor="w")
            self._preamble = Tk.Entry(box)
            self._preamble.pack(expand=True, fill="x", ipady=4, pady=5, padx=5, side="left", anchor="e")
            self.set_default_preamble()

            self._askfilename_button = Tk.Button(box, text="Select...",
                                           command=self.select_preamble_file)
            self._askfilename_button.pack(ipadx=10, ipady=4, pady=5, padx=5, side="left")

            box.pack(fill="x", pady=0, expand=True)

            # Frame holding the advanced settings and the tex command
            box2 = Tk.Frame(self._frame, relief="flat")
            box2.pack(fill="x", pady=5, expand=True)

            # Frame box for tex command
            self._tex_command_tk_str = Tk.StringVar()
            self._tex_command_tk_str.set(self.current_texcmd)
            box = Tk.Frame(box2, relief="groove", borderwidth=2)
            label = Tk.Label(box, text="Command:")
            label.pack(pady=2, padx=5, anchor="w")
            for tex_command in self.TEX_COMMANDS:
                Tk.Radiobutton(box, text=tex_command, variable=self._tex_command_tk_str,
                               value=tex_command, command=self.on_texcmd_change).pack(side="left", expand=False, anchor="w")
            box.pack(side=Tk.RIGHT, fill="x", pady=5, expand=True)


            # Frame box for scale factor and reset buttons
            box = Tk.Frame(self._frame, relief="groove", borderwidth=2)
            label = Tk.Label(box, text="Scale factor:")
            label.pack(pady=2, padx=5, anchor="w")

            validation_command = (self._root.register(self.validate_spinbox_input),
                                  '%d', '%i', '%P', '%s', '%S', '%v', '%V', '%W')
            self._scale = Tk.Spinbox(box, from_=0.001, to=10, increment=0.001, validate="key",
                                     validatecommand=validation_command)
            self._scale.pack(expand=True, fill="x", ipady=4, pady=5, padx=5, side="left", anchor="e")
            self._scale.delete(0, "end")
            self._scale.insert(0, self.scale_factor_after_loading())

            reset_scale = self.current_scale_factor if self.current_scale_factor else self.global_scale_factor
            self._reset_button = Tk.Button(box, text="Reset ({0:.3f})".format(reset_scale),
                                           command=self.reset_scale_factor)
            self._reset_button.pack(ipadx=10, ipady=4, pady=5, padx=5, side="left")
            if self.text == "":
                self._reset_button.config(state=Tk.DISABLED)

            self._global_button = Tk.Button(box, text="As previous ({0:.3f})".format(self.global_scale_factor),
                                            command=self.use_global_scale_factor)
            self._global_button.pack(ipadx=10, ipady=4, pady=5, padx=5, side="left")

            box.pack(fill="x", pady=5, expand=True)

            # Alignment
            box = Tk.Frame(self._frame, relief="groove", borderwidth=2)
            label = Tk.Label(box, text="Alignment to existing node:")
            label.pack(pady=2, padx=5, anchor="w")

            self._alignment_tk_str = Tk.StringVar() # Does not work in ctor, and Tk.Tk() in front opens 2nd window
            self._alignment_tk_str.set(self.current_alignment) # Variable holding the radio button selection

            alignment_index_list = [0, 3, 6, 1, 4, 7, 2, 5, 8] # To pick labels columnwise: xxx-left, xxx-center, ...
            vbox = None
            tk_state = Tk.DISABLED if self.text == "" else Tk.NORMAL
            for i, ind in enumerate(alignment_index_list):
                if i % 3 == 0:
                    vbox = Tk.Frame(box)
                Tk.Radiobutton(vbox, text=self.ALIGNMENT_LABELS[ind], variable=self._alignment_tk_str,
                               value=self.ALIGNMENT_LABELS[ind], state=tk_state).pack(expand=True, anchor="w")
                if (i + 1) % 3 == 0:
                    vbox.pack(side="left", fill="x", expand=True)
            box.pack(fill="x")

            # Word wrap status
            self._word_wrap_tkval = Tk.BooleanVar()
            self._word_wrap_tkval.set(self._gui_config.get("word_wrap", self.DEFAULT_WORDWRAP))

            # Frame with text input field and word wrap checkbox
            box = Tk.Frame(self._frame, relief="groove", borderwidth=2)
            ibox = Tk.Frame(box)
            label = Tk.Label(ibox, text="LaTeX code:")
            self._word_wrap_checkbotton = Tk.Checkbutton(ibox, text="Word wrap", variable=self._word_wrap_tkval,
                                                         onvalue=True, offvalue=False, command=self.cb_word_wrap)
            label.pack(pady=0, padx=5, side = "left", anchor="w")
            self._word_wrap_checkbotton.pack(pady=0, padx=5, side = "right", anchor="w")
            ibox.pack(expand=True, fill="both", pady=0, padx=0)

            ibox = Tk.Frame(box)
            iibox = Tk.Frame(ibox)
            self._text_box = Tk.Text(iibox, width=70, height=12) # 70 chars, 12 lines
            hscrollbar = Tk.Scrollbar(iibox, orient=Tk.HORIZONTAL, command=self._text_box.xview)
            self._text_box["xscrollcommand"]=hscrollbar.set
            self._text_box.pack(expand=True, fill="both", pady=0, padx=1, anchor = "w")
            hscrollbar.pack(expand=True, fill="both", pady=2, padx=5)

            vscrollbar = Tk.Scrollbar(ibox, orient=Tk.VERTICAL, command=self._text_box.yview)
            self._text_box["yscrollcommand"]=vscrollbar.set
            iibox.pack(expand=True, fill="both", pady=0, padx=1, side="left", anchor="e")
            vscrollbar.pack(expand=True, fill="y", pady=2, padx=1, side = "left", anchor = "e")
            ibox.pack(expand=True, fill="both", pady=0, padx=5)

            self._text_box.insert(Tk.END, self.text)
            self._text_box.configure(wrap=Tk.WORD if self._word_wrap_tkval.get() else Tk.NONE)

            box.pack(fill="x", pady=2)

            # OK and Cancel button
            box = Tk.Frame(self._frame)
            self._ok_button = Tk.Button(box, text="OK", command=self.cb_ok)
            self._ok_button.pack(ipadx=10, ipady=4, pady=5, padx=5, side="left")
            self._cancel = Tk.Button(box, text="Cancel", command=self.cb_cancel)
            self._cancel.pack(ipadx=10, ipady=4, pady=5, padx=5, side="right")
            box.pack(expand=False)

            # Ensure that the window opens centered on the screen
            self._root.update()

            screen_width = self._root.winfo_screenwidth()
            screen_height = self._root.winfo_screenheight()
            window_width = self._root.winfo_width()
            window_height = self._root.winfo_height()
            window_xpos = (screen_width/2) - (window_width/2)
            window_ypos = (screen_height/2) - (window_height/2)
            # textext-improved: centre on Inkscape's window instead (Tk uses the main display's origin)
            target = macos_front.find_window_bounds(pids=(os.getppid(),))
            if target is not None:
                window_xpos, window_ypos = macos_front.centered_position(
                    target["cg"], (window_width, window_height), target["cg"])
            self._root.geometry('%dx%d+%d+%d' % (window_width, window_height, window_xpos, window_ypos))

            # Update status
            self.on_texcmd_change()

            # textext-improved: bring the dialog to the front (macOS opens it behind Inkscape)
            def bring_to_front():
                try:
                    macos_front.activate_current_process()
                    self._root.lift()
                    self._root.attributes('-topmost', True)
                    self._root.after(400, lambda: self._root.attributes('-topmost', False))
                    self._root.focus_force()
                except Exception:
                    pass
            self._root.after(50, bring_to_front)

            self._root.mainloop()
            return self._gui_config

        def _ask_approval(self):
            return TkMsgBoxes.askyesno(self.APPROVAL_TITLE, self.APPROVAL_QUESTION, icon="warning", default="no",
                                       parent=self._root)

        def cb_ok(self, widget=None, data=None):
            if not self.approve_compile():
                return
            try:
                self.global_scale_factor = float(self._scale.get())
            except ValueError:
                TkMsgBoxes.showerror("Scale factor error",
                                     "Please enter a valid floating point number for the scale factor!")
                return
            self.text = self._text_box.get(1.0, Tk.END)
            self.preamble_file = self._preamble.get()

            try:
                self.callback(self.text, self.preamble_file, self.global_scale_factor, self._alignment_tk_str.get(),
                              self._tex_command_tk_str.get())
            except Exception as error:
                self.show_error_dialog("TexText Error",
                                  "Error occurred while converting text from Latex to SVG:",
                                  error)
                return False

            self._frame.quit()
            return False

        def cb_word_wrap(self, widget=None, data=None):
            self._text_box.configure(wrap=Tk.WORD if self._word_wrap_tkval.get() else Tk.NONE)
            self._gui_config["word_wrap"] = self._word_wrap_tkval.get()

        def on_texcmd_change(self):
            self.using_tex = self._tex_command_tk_str.get() != "typst"
            self.set_default_preamble()

        def set_default_preamble(self):
            self._preamble.delete(0, Tk.END)
            if self.using_tex:
                self._preamble.insert(Tk.END, self.latex_default_preamble_file)
            else:
                self._preamble.insert(Tk.END, self.typst_default_preamble_file)

        def reset_scale_factor(self, _=None):
            self._scale.delete(0, "end")
            self._scale.insert(0, self.current_scale_factor)

        def use_global_scale_factor(self, _=None):
            self._scale.delete(0, "end")
            self._scale.insert(0, self.global_scale_factor)

        def select_preamble_file(self):
            if self.using_tex:
                file_types = (("LaTeX files", "*.tex"), ("all files", "*.*"))
            else:
                file_types = (("Typst files", "*.typ"), ("all files", "*.*"))
            file_name = TkFileDialogs.askopenfilename(initialdir=os.path.dirname(self._preamble.get()),
                                                      title="Select preamble file",
                                                      filetypes=file_types)
            if file_name is not None:
                self._preamble.delete(0, Tk.END)
                self._preamble.insert(Tk.END, file_name)

        def show_error_dialog(self, title, message_text, exception):

            # ToDo: Check Windows behavior!! --> -disable
            self._root.wm_attributes("-topmost", False)

            err_dialog = Tk.Toplevel(self._frame)
            err_dialog.minsize(300, 400)
            err_dialog.transient(self._frame)
            err_dialog.focus_force()
            err_dialog.grab_set()

            def add_textview(header, text):
                err_dialog_frame = Tk.Frame(err_dialog)
                err_dialog_label = Tk.Label(err_dialog_frame, text=header)
                err_dialog_label.pack(side='top', fill=Tk.X)
                err_dialog_text = Tk.Text(err_dialog_frame, height=10)
                err_dialog_text.insert(Tk.END, text)
                err_dialog_text.pack(side='left', fill=Tk.Y)
                err_dialog_scrollbar = Tk.Scrollbar(err_dialog_frame)
                err_dialog_scrollbar.pack(side='right', fill=Tk.Y)
                err_dialog_scrollbar.config(command=err_dialog_text.yview)
                err_dialog_text.config(yscrollcommand=err_dialog_scrollbar.set)
                err_dialog_frame.pack(side='top')

            def close_error_dialog():
                # ToDo: Check Windows behavior!! -disable
                self._root.wm_attributes("-topmost", True)
                err_dialog.destroy()

            err_dialog.protocol("WM_DELETE_WINDOW", close_error_dialog)

            add_textview(message_text, str(exception))

            if isinstance(exception, TexTextCommandFailed):
                if exception.stdout:
                    add_textview('Stdout:', exception.stdout.decode('utf-8'))

                if exception.stderr:
                    add_textview('Stderr:', exception.stderr.decode('utf-8'))

            add_textview('Traceback:', '\n'.join(traceback.format_exception(exception)))

            close_button = Tk.Button(err_dialog, text='OK', command=close_error_dialog)
            close_button.pack(side='top', fill='x', expand=True)

    return AskTextTK


def load_asktext_gtk(use_gtk_source=None):
    """
    Returns a subclass of AskText that uses GTK.

    May raise ImportError, TypeError, ValueError.

    :param use_gtk_source: If None, try to use GTKSourceView, if unavailable then use fallback.
    If True, raise error if not available. If False, never use.
    """
    import gi
    gi.require_version("Gtk", "3.0")

    # The import statement
    # from gi.repository import Gtk
    # writes a warning into stderr under Python 3.10 which always pops up after the
    # extensions has been executed:
    # "DynamicImporter.exec_module() not found; falling back to load_module()"
    # We redirect stderr here into a string, check if
    # this warning has been writen and silently discard it. If something else has
    # been written to stderr we pass it to stderr.
    # Related issues:
    # https://gitlab.com/inkscape/extensions/-/issues/463
    # ToDo: Remove the stuff around the import statement when this has been fixed in
    #       updated Python 3.10 releases or is properly handled by Inkscape
    # ======
    from contextlib import redirect_stderr
    import io
    with redirect_stderr(io.StringIO()) as h:
        from gi.repository import Gtk

    # Sort out messages matching the ImportWarning, keep all others and send them to stderr
    for msg in (val for val in h.getvalue().splitlines(keepends=True)
                    if val and val.find("ImportWarning: DynamicImporter") == -1):
        sys.stderr.write(msg)
    # ======

    from gi.repository import Gdk, GdkPixbuf, GLib, GObject

    # If successful, try GTKSourceView (bonus points!)
    # unfortunately, with Inkscape being 32bit on OSX, I couldn't get GTKSourceView to work, yet
    GtkSource = None
    if use_gtk_source in (True, None):
        try:
            gi.require_version('GtkSource', '4')
            from gi.repository import GtkSource
        except (ImportError, TypeError, ValueError) as _:
            if use_gtk_source:
                raise

    LatexCompletionProvider = None
    if GtkSource is not None:
        class LatexCompletionProvider(GObject.Object, GtkSource.CompletionProvider):
            """textext-improved: completes LaTeX commands after a backslash and environment names
            inside \\begin{...}/\\end{...}. Matching logic lives in latex_completion.py."""

            MAX_PROPOSALS = 60

            def __init__(self, asktext):
                GObject.Object.__init__(self)
                self._asktext = asktext
                self._templates = {}

            def do_get_name(self):
                return "LaTeX"

            def do_get_priority(self):
                return 10

            def do_get_activation(self):
                return GtkSource.CompletionActivation.INTERACTIVE | GtkSource.CompletionActivation.USER_REQUESTED

            @staticmethod
            def _context_iter(context):
                result = context.get_iter()
                # GtkSource 4 returns (valid, iter); older bindings return the iter alone
                if isinstance(result, tuple):
                    return result[1] if result[0] else None
                return result

            @staticmethod
            def _prefix_at(text_iter):
                line_start = text_iter.copy()
                line_start.set_line_offset(0)
                return latex_completion.find_prefix(line_start.get_text(text_iter))

            def do_match(self, context):
                text_iter = self._context_iter(context)
                return text_iter is not None and self._prefix_at(text_iter) is not None

            def do_populate(self, context):
                proposals = []
                text_iter = self._context_iter(context)
                found = self._prefix_at(text_iter) if text_iter is not None else None
                self._templates = {}
                if found is not None:
                    kind, prefix, _ = found
                    user_requested = context.get_activation() & GtkSource.CompletionActivation.USER_REQUESTED
                    if kind == "command" and (len(prefix) >= 2 or user_requested):
                        extra = latex_completion.user_commands(self._asktext.preamble_text(),
                                                               self._asktext.buffer_text())
                        templates = latex_completion.match_commands(prefix, extra)
                    elif kind == "env":
                        templates = latex_completion.match_environments(prefix)
                    else:
                        templates = []
                    for template in templates[:self.MAX_PROPOSALS]:
                        self._templates[template] = kind
                        proposals.append(GtkSource.CompletionItem(label=template, text=template))
                context.add_proposals(self, proposals, True)

            def do_activate_proposal(self, proposal, text_iter):
                template = proposal.get_label()
                kind = self._templates.get(template)
                found = self._prefix_at(text_iter)
                if kind is None or found is None:
                    return False
                _, _, start_offset = found
                text_buffer = text_iter.get_buffer()
                start = text_iter.copy()
                start.set_line_offset(start_offset)
                end = text_iter.copy()

                if kind == "env":
                    line_start = text_iter.copy()
                    line_start.set_line_offset(0)
                    line_text = line_start.get_text(text_iter)
                    is_begin = line_text.rfind("\\begin") > line_text.rfind("\\end")
                    indent = line_text[:len(line_text) - len(line_text.lstrip())]
                    insert, cursor = latex_completion.expand_environment(template, is_begin, indent)
                    if end.get_char() == "}":  # an auto-closed brace is replaced, not doubled
                        end.forward_char()
                else:
                    insert, cursor = latex_completion.expand_command(template)

                text_buffer.begin_user_action()
                text_buffer.delete(start, end)
                mark = text_buffer.create_mark(None, start, True)
                text_buffer.insert(start, insert)
                cursor_iter = text_buffer.get_iter_at_mark(mark)
                cursor_iter.forward_chars(cursor)
                text_buffer.place_cursor(cursor_iter)
                text_buffer.delete_mark(mark)
                text_buffer.end_user_action()
                return True

    def set_monospace_font(text_view, font_size):
        """
        Set the font to monospace in the text view
        :param text_view: A GTK TextView
        :param font_size: The font size in the TextView in pt
        """
        try:
            from gi.repository import Pango
            font_desc = Pango.FontDescription('monospace %d' % (font_size))
            if font_desc:
                text_view.modify_font(font_desc)
        except ImportError:
            pass

    class AskTextGTKSource(AskText):
        """GTK + Source Highlighting for editing TexText objects"""

        def __init__(self, version_str, text, preamble_file, global_scale_factor, current_scale_factor, current_alignment,
                     current_texcmd, tex_commands, gui_config):
            super(AskTextGTKSource, self).__init__(version_str, text, preamble_file, global_scale_factor, current_scale_factor,
                                                   current_alignment, current_texcmd, tex_commands, gui_config)
            self._preview = None  # type: Gtk.Image
            self._pixbuf = None  # type: GdkPixbuf
            self.preview_representation = "SCALE"  # type: str
            self._preview_scroll_window = None  # type: Gtk.ScrolledWindow
            self._scale_adj = None
            self._texcmd_cbox = None
            self._preview_callback = None
            self._source_view = None
            self._preamble_delete_btn = None
            # textext-improved: live preview / completion state
            self._live_timer = None
            self._live_thread = None
            self._live_limit = None
            self._live_started = 0
            self._live_pending = False
            self._live_pending_dialog = False
            self._live_generation = 0
            self._preview_error_label = None
            self._math_mode_cbox = None
            self._completion_visible = False
            self._completion_provider = None

            self.buffer_actions = [
                ('Open', Gtk.STOCK_OPEN, '_Open', '<control>O', 'Open a file', self.open_file_cb)
            ]

            if GtkSource is not None:
                self._view_actions = [
                    ('FileMenu', None, '_File'),
                    ('ViewMenu', None, '_View'),
                    ('SettingsMenu', None, '_Settings'),
                    ('FontSize', None, 'Editor Font Si_ze'),
                    ('NewNodeContent', None, '_New Node Content'),
                    ('CloseShortcut', None, 'Close TexText _Shortcut'),
                    ('TabsWidth', None, '_Tabs Width'),
                ]
            else:
                self._view_actions = [
                    ('FileMenu', None, '_File'),
                    ('ViewMenu', None, '_View'),
                    ('SettingsMenu', None, '_Settings'),
                    ('FontSize', None, 'Editor Font Si_ze'),
                    ('NewNodeContent', None, '_New Node Content'),
                    ('CloseShortcut', None, '_Close TexText Shortcut'),
                ]

            self._toggle_actions = [
                ('ShowNumbers', None, 'Show _Line Numbers', None,
                 'Toggle visibility of line numbers in the left margin', self.numbers_toggled_cb),
                ('AutoIndent', None, 'Enable _Auto Indent', None, 'Toggle automatic auto indentation of text',
                 self.auto_indent_toggled_cb),
                ('InsertSpaces', None, 'Insert _Spaces Instead of Tabs', None,
                 'Whether to insert space characters when inserting tabulations', self.insert_spaces_toggled_cb)
            ]

            self._word_wrap_action = [
                ('WordWrap', None, '_Word Wrap', None,
                 'Wrap long lines in editor to avoid horizontal scrolling', self.word_wrap_toggled_cb)
            ]

            self._font_size_actions = [
                ('FontSize11', None, '1_1 pt', None, 'Set editor font size to 11pt', 0),
                ('FontSize12', None, '1_2 pt', None, 'Set editor font size to 12pt', 1),
                ('FontSize14', None, '1_4 pt', None, 'Set editor font size to 14pt', 2),
                ('FontSize16', None, '1_6 pt', None, 'Set editor font size to 16pt', 3)
            ]
            font_size = "\n".join(
                ['<menuitem action=\'%s\'/>' % action for (action, _, _, _, _, _) in self._font_size_actions])

            self._preview_white_background_action = [
                ('WhitePreviewBackground', None, 'White preview background', None,
                 'Set preview background to white', self.on_preview_background_chagned)
            ]

            self._live_preview_action = [
                ('LivePreview', None, '_Live Preview', None,
                 'Update the preview automatically while typing', self.live_preview_toggled_cb)
            ]

            self._autocomplete_action = [
                ('AutoComplete', None, 'Auto-_complete LaTeX', None,
                 'Suggest LaTeX commands after a backslash and environments in \\begin{}', self.autocomplete_toggled_cb)
            ]

            self._confirm_close_action = [
                ('ConfirmClose', None, '_Confirm Closing of Window', None,
                 'Request confirmation for closing the window when text has been changed', self.confirm_close_toggled_cb)
            ]

            self._radio_actions = [
                ('TabsWidth%d' % num, None, '%d' % num, None, 'Set tabulation width to %d spaces' % num, num) for num in
                range(2, 13, 2)]

            gtksourceview_ui_additions = "" if GtkSource is None else """
              <menuitem action='ShowNumbers'/>
              <menuitem action='AutoIndent'/>
              <menuitem action='InsertSpaces'/>
              <menu action='TabsWidth'>
                %s
              </menu>
              """ % "\n".join(['<menuitem action=\'%s\'/>' % action for (action, _, _, _, _, _) in self._radio_actions])

            self._new_node_content_actions = [
                #     name of action ,   stock id,    label, accelerator,  tooltip, callback/value
                ('NewNodeContentEmpty', None, '_Empty', None, 'New node will be initialized with empty content', 0),
                ('NewNodeContentInlineMath', None, '_Inline math', None, 'New node will be initialized with $ $', 1),
                ('NewNodeContentDisplayMath', None, '_Display math', None, 'New node will be initialized with $$ $$', 2)
            ]
            new_node_content = "\n".join(
                ['<menuitem action=\'%s\'/>' % action for (action, _, _, _, _, _) in self._new_node_content_actions])

            self._close_shortcut_actions = [
                ('CloseShortcutEscape', None, '_ESC', None, 'TexText window closes when pressing ESC', 0),
                ('CloseShortcutCtrlQ', None, 'CTRL + _Q', None, 'TexText window closes when pressing CTRL + Q', 1),
                ('CloseShortcutNone', None, '_None', None, 'No shortcut for closing TexText window', 2)
            ]
            close_shortcut = "\n".join(
                ['<menuitem action=\'%s\'/>' % action for (action, _, _, _, _, _) in self._close_shortcut_actions])

            self._view_ui_description = """
            <ui>
              <menubar name='MainMenu'>
                <menu action='FileMenu'>
                  <menuitem action='Open'/>
                </menu>
                <menu action='ViewMenu'>
                  <menu action='FontSize'>
                    {font_size}
                  </menu>
                  <menuitem action='WordWrap'/>
                  {additions}
                  <menuitem action='WhitePreviewBackground'/>
                  <menuitem action='LivePreview'/>
                  {autocomplete}
                </menu>
                <menu action='SettingsMenu'>
                  <menu action='NewNodeContent'>
                    {new_node_content}
                  </menu>
                  <menu action='CloseShortcut'>
                    {close_shortcut}
                  </menu>
                  <menuitem action='ConfirmClose'/>
                </menu>
              </menubar>
            </ui>
            """.format(additions=gtksourceview_ui_additions, font_size=font_size,
                       new_node_content=new_node_content, close_shortcut=close_shortcut,
                       autocomplete="" if GtkSource is None else "<menuitem action='AutoComplete'/>")

        @staticmethod
        def open_file_cb(_, text_buffer):
            """
            Present file chooser to select a source code file
            :param text_buffer: The target text buffer to show the loaded text in
            """
            chooser = Gtk.FileChooserDialog('Open file...', None,
                                            Gtk.FileChooserAction.OPEN,
                                            (Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                                             Gtk.STOCK_OPEN, Gtk.ResponseType.OK))
            response = chooser.run()
            if response == Gtk.ResponseType.OK:
                filename = chooser.get_filename()
                if filename:
                    AskTextGTKSource.open_file(text_buffer, filename)
            chooser.destroy()

        @staticmethod
        def update_position_label(text_buffer, asktext, view):
            """
            Update the position label below the source code view
            :param (AskTextGTKSource) asktext:
            :param text_buffer:
            :param view:
            """
            iterator = text_buffer.get_iter_at_mark(text_buffer.get_insert())
            nchars = iterator.get_offset()
            row = iterator.get_line() + 1
            start = iterator.copy()
            start.set_line_offset(0)
            col = 0

            if GtkSource is not None:
                tabwidth = view.get_tab_width()
                while start.compare(iterator) < 0:
                    if start.get_char() == '\t':
                        col += tabwidth - col % tabwidth
                    else:
                        col += 1
                    start.forward_char()
                asktext.pos_label.set_text('char: %d, line: %d, column: %d' % (nchars, row, col + 1))
            else:
                asktext.pos_label.set_text('char: %d, line: %d' % (nchars, row))

        @staticmethod
        def load_file(text_buffer, path):
            """
            Load text from a file into a text buffer
            :param text_buffer: the GTK text buffer
            :param path: where to load the file from
            :returns: True, if successful
            """

            try:
                with open(path) as file_handle:
                    text = file_handle.read()
            except IOError:
                print("Couldn't load file: %s", path)
                return False
            text_buffer.set_text(text)

            text_buffer.set_modified(True)
            text_buffer.place_cursor(text_buffer.get_start_iter())
            return True

        @staticmethod
        def open_file(text_buffer, filename):
            """
            Open a text file via its name
            :param text_buffer: Where to put the loaded text
            :param filename: File name
            """

            if os.path.isabs(filename):
                path = filename
            else:
                path = os.path.abspath(filename)

            AskTextGTKSource.load_file(text_buffer, path)

        # Callback methods for the various menu items at the top of the window
        def numbers_toggled_cb(self, action, sourceview):
            sourceview.set_show_line_numbers(action.get_active())
            self._gui_config["line_numbers"] = action.get_active()

        def auto_indent_toggled_cb(self, action, sourceview):
            sourceview.set_auto_indent(action.get_active())
            self._gui_config["auto_indent"] = action.get_active()

        def insert_spaces_toggled_cb(self, action, sourceview):
            sourceview.set_insert_spaces_instead_of_tabs(action.get_active())
            self._gui_config["insert_spaces"] = action.get_active()

        def word_wrap_toggled_cb(self, action, sourceview):
            sourceview.set_wrap_mode(Gtk.WrapMode.WORD if action.get_active() else Gtk.WrapMode.NONE)
            self._gui_config["word_wrap"] = action.get_active()

        def on_preview_background_chagned(self, action, sourceview):
            self._gui_config["white_preview_background"] = action.get_active()
            self.schedule_live_preview()

        def live_preview_toggled_cb(self, action, sourceview):
            self._gui_config["live_preview"] = action.get_active()
            if action.get_active():
                self.schedule_live_preview(delay_ms=0)

        def autocomplete_toggled_cb(self, action, sourceview):
            self._gui_config["autocomplete"] = action.get_active()
            if self._completion_provider is None:
                return
            completion = sourceview.get_completion()
            if action.get_active():
                completion.unblock_interactive()
            else:
                completion.block_interactive()

        def tabs_toggled_cb(self, action, previous_value, sourceview):
            sourceview.set_tab_width(action.get_current_value())
            self._gui_config["tab_width"] = action.get_current_value()

        def new_node_content_cb(self, action, previous_value, sourceview):
            self._gui_config["new_node_content"] = self.NEW_NODE_CONTENT[action.get_current_value()]

        def font_size_cb(self, action, previous_value, sourceview):
            self._gui_config["font_size"] = self.FONT_SIZE[action.get_current_value()]
            set_monospace_font(sourceview, self._gui_config["font_size"])

        def close_shortcut_cb(self, action, previous_value, sourceview):
            self._gui_config["close_shortcut"] = self.CLOSE_SHORTCUT[action.get_current_value()]
            self._cancel_button.set_tooltip_text(
                "Don't save changes ({})".format(self._close_shortcut_actions[action.get_current_value()][2]).replace(
                    "_", ""))

        def confirm_close_toggled_cb(self, action, sourceview):
            self._gui_config["confirm_close"] = action.get_active()

        def cb_key_press(self, widget, event, data=None):
            """
            Handle keyboard shortcuts
            :param widget:
            :param event:
            :param data:
            :return: True, if a shortcut was recognized and handled
            """

            ctrl_is_pressed = Gdk.ModifierType.CONTROL_MASK & event.state
            # textext-improved: while the completion popup is open, Escape/Return belong to it
            if self._completion_visible and Gdk.keyval_name(event.keyval) in ('Escape', 'Return', 'Tab'):
                return False
            if Gdk.keyval_name(event.keyval) == 'Return' and ctrl_is_pressed:
                self._ok_button.clicked()
                return True

            # Show/ update Preview shortcut (CTRL+P)
            if Gdk.keyval_name(event.keyval) == 'p' and ctrl_is_pressed:
                self._preview_button.clicked()
                return True

            # Cancel dialog via shortcut if set by the user
            close_shortcut_value = self._gui_config.get("close_shortcut", self.DEFAULT_CLOSE_SHORTCUT)
            if (close_shortcut_value == 'Escape' and Gdk.keyval_name(event.keyval) == 'Escape') or \
               (close_shortcut_value == 'CtrlQ' and Gdk.keyval_name(event.keyval) == 'q' and
                ctrl_is_pressed):
                self._cancel_button.clicked()
                return True

            return False

        def _ask_approval(self):
            dlg = Gtk.MessageDialog(self._window, Gtk.DialogFlags.MODAL, Gtk.MessageType.WARNING, Gtk.ButtonsType.NONE)
            dlg.set_markup("<b>{}</b>\n\n{}".format(GLib.markup_escape_text(self.APPROVAL_TITLE),
                                                    GLib.markup_escape_text(self.APPROVAL_QUESTION)))
            dlg.add_button("Don't compile", Gtk.ResponseType.CANCEL)
            dlg.add_button("Compile", Gtk.ResponseType.YES)
            dlg.set_default_response(Gtk.ResponseType.CANCEL)
            dlg.set_title(self.APPROVAL_TITLE)
            res = dlg.run()
            dlg.destroy()
            return res == Gtk.ResponseType.YES

        def cb_ok(self, widget=None, data=None):
            if not self.approve_compile():
                return False
            text_buffer = self._source_buffer
            self.text = text_buffer.get_text(text_buffer.get_start_iter(),
                                             text_buffer.get_end_iter(), True)

            if isinstance(self._preamble_widget, Gtk.FileChooser):
                self.preamble_file = self._preamble_widget.get_filename()
                if not self.preamble_file:
                    self.preamble_file = ""
            else:
                self.preamble_file = self._preamble_widget.get_text()

            self.global_scale_factor = self._scale_adj.get_value()

            try:
                self.callback(self.text, self.preamble_file, self.global_scale_factor,
                              self.ALIGNMENT_LABELS[self._alignment_combobox.get_active()],
                              self.TEX_COMMANDS[self._texcmd_cbox.get_active()].lower(),
                              math_mode=self.current_math_mode)
            except Exception as error:
                self.show_error_dialog("TexText Error",
                                       "Error occurred while converting text from Latex to SVG:",
                                       error)
                return False

            self.cancel_live_preview()
            Gtk.main_quit()
            return False

        def cb_cancel(self, widget=None, data=None):
            """Callback for Cancel button"""
            self.window_deleted_cb(widget, None, None)

        def cb_compiler_changed(self, combo_box):
            self.using_tex = self.TEX_COMMANDS[self._texcmd_cbox.get_active()] != "typst"
            self.set_default_preamble()
            self.schedule_live_preview()

        def cb_math_mode_changed(self, combo_box):
            self.current_math_mode = mathmode.MATH_MODES[combo_box.get_active()]
            self._gui_config["math_mode"] = self.current_math_mode
            self.schedule_live_preview(delay_ms=0)

        def set_default_preamble(self):
            if self.using_tex:
                preamble_file_str = self.latex_default_preamble_file
            else:
                preamble_file_str = self.typst_default_preamble_file

            if hasattr(Gtk, 'FileChooserButton'):
                file_path = os.path.abspath(preamble_file_str)
                self._preamble_widget.set_filename(file_path)
            else:
                self._preamble_widget.set_text(preamble_file_str)

        def move_cursor_cb(self, text_buffer, cursoriter, mark, view):
            self.update_position_label(text_buffer, self, view)

        def window_deleted_cb(self, widget, event, view):
            if (self._gui_config.get("confirm_close", self.DEFAULT_CONFIRM_CLOSE)
                    and self._source_buffer.get_text(self._source_buffer.get_start_iter(),
                                                     self._source_buffer.get_end_iter(), True) != self.text):
                dlg = Gtk.MessageDialog(self._window, Gtk.DialogFlags.MODAL, Gtk.MessageType.QUESTION, Gtk.ButtonsType.NONE)
                dlg.set_markup(
                    "<b>Do you want to close TexText without save?</b>\n\n"
                    "Your changes will be lost if you don't save them."
                )
                dlg.add_button("Continue editing", Gtk.ResponseType.CLOSE) \
                    .set_image(Gtk.Image.new_from_stock(Gtk.STOCK_GO_BACK, Gtk.IconSize.BUTTON))
                dlg.add_button("Close without save", Gtk.ResponseType.YES) \
                    .set_image(Gtk.Image.new_from_stock(Gtk.STOCK_CLOSE, Gtk.IconSize.BUTTON))

                dlg.set_title("Close without save?")
                res = dlg.run()
                dlg.destroy()
                if res in (Gtk.ResponseType.CLOSE, Gtk.ResponseType.DELETE_EVENT):
                    return True

            self.cancel_live_preview()
            Gtk.main_quit()
            return False

        def update_preview(self, widget):
            """Preview button / CTRL+P: render now in the background; errors open the full dialog"""
            self.schedule_live_preview(delay_ms=0, force=True, error_dialog=True)

        # ---------- textext-improved: live preview
        def buffer_text(self):
            if self._source_buffer is None:
                return ""
            return self._source_buffer.get_text(self._source_buffer.get_start_iter(),
                                                self._source_buffer.get_end_iter(), True)

        def current_preamble_file(self):
            if isinstance(self._preamble_widget, Gtk.FileChooser):
                preamble = self._preamble_widget.get_filename() or ""
            else:
                preamble = self._preamble_widget.get_text()
            return os.path.abspath(preamble) if preamble else ""

        def preamble_text(self):
            path = self.current_preamble_file()
            try:
                if path and os.path.isfile(path):
                    with open(path, encoding="utf-8", errors="replace") as f:
                        return f.read()
            except OSError:
                pass
            return ""

        def schedule_live_preview(self, widget=None, delay_ms=None, force=False, error_dialog=False):
            """(Re)start the typing-pause timer; when it fires, render the preview in the background"""
            if self._preview_callback is None or self._source_buffer is None:
                return
            if not force and not self._gui_config.get("live_preview", self.DEFAULT_LIVE_PREVIEW):
                return
            if self.needs_approval:
                # Only a click on Preview (or Save) asks; opening the node or typing just says why nothing happens
                if not force or not self.approve_compile():
                    self._show_approval_notice()
                    return
                self._set_preview_error(None)
            if self._live_timer is not None:
                GLib.source_remove(self._live_timer)
                self._live_timer = None
            if error_dialog:
                self._live_pending_dialog = True
            delay = self.LIVE_PREVIEW_DELAY_MS if delay_ms is None else delay_ms
            self._live_timer = GLib.timeout_add(max(delay, 1), self._live_timer_fired)

        def cancel_live_preview(self):
            if self._live_timer is not None:
                GLib.source_remove(self._live_timer)
                self._live_timer = None
            self._live_pending = False
            self._live_generation += 1  # results of a render still running are discarded
            if self._live_thread is not None:
                # End its compiler, and give it a moment to delete its temporary folder.
                self._live_limit.stop()
                self._live_thread.join(timeout=2)

        def _live_timer_fired(self):
            self._live_timer = None
            if self._live_thread is not None:
                self._live_pending = True  # one render at a time; rerun with the latest text when it ends
                if time.monotonic() - self._live_started > self.LIVE_PREVIEW_PATIENCE_S:
                    # it is stuck, and its text is outdated anyway
                    self._live_generation += 1
                    self._live_limit.stop()
            else:
                self._start_live_render()
            return False

        def _start_live_render(self):
            text = self.buffer_text()
            show_dialog = self._live_pending_dialog
            self._live_pending_dialog = False
            if not text.strip():
                self._set_preview_error(None)
                self._preview_scroll_window.hide()
                return
            self._live_generation += 1
            args = (self._live_generation, show_dialog, text, self.current_preamble_file(),
                    self.TEX_COMMANDS[self._texcmd_cbox.get_active()].lower(),
                    self._gui_config.get("white_preview_background", self.DEFAULT_PREVIEW_WHITE_BACKGROUND),
                    self.current_math_mode)
            self._live_started = time.monotonic()
            self._live_limit = CommandLimit(self.LIVE_PREVIEW_TIMEOUT_S)
            self._live_thread = threading.Thread(target=self._live_render_worker, args=(self._live_limit,) + args, daemon=True)
            self._live_thread.start()

        def _live_render_worker(self, limit, generation, show_dialog, text, preamble, tex_command, white_bg, math_mode):
            """Runs in a worker thread: no GTK calls here, results go back via GLib.idle_add"""
            captured = {}

            def keep_png(path):
                # the PNG lives in a temporary directory that is deleted when the render returns
                with open(path, "rb") as f:
                    captured["png"] = f.read()

            try:
                with limit:
                    self._preview_callback(text, preamble, keep_png, tex_command, white_bg, math_mode=math_mode)
                GLib.idle_add(self._live_render_done, generation, show_dialog, captured.get("png"), None)
            except Exception as error:
                GLib.idle_add(self._live_render_done, generation, show_dialog, None, error)

        def _live_render_done(self, generation, show_dialog, png, error):
            self._live_thread = None
            if generation == self._live_generation:
                if png:
                    try:
                        loader = GdkPixbuf.PixbufLoader()
                        loader.write(png)
                        loader.close()
                        self._pixbuf = loader.get_pixbuf()
                        self._preview_scroll_window.set_has_tooltip(False)
                        self._set_preview_error(None)
                        self.update_preview_representation()
                    except Exception as load_error:
                        self._set_preview_error(load_error)
                elif error is not None:
                    # keep the last good image; show the error beneath it
                    self._set_preview_error(error)
                    if show_dialog:
                        self.show_error_dialog("TexText Error", "Error occurred while generating preview:", error)
            if self._live_pending:
                self._live_pending = False
                self._start_live_render()
            return False

        def _show_approval_notice(self):
            if self._preview_error_label is None:
                return
            self._preview_error_label.set_text(
                "No preview yet: this node wasn't compiled by you on this computer. "
                "Read its code, then press Preview (CTRL+P) to compile it.")
            self._preview_error_label.set_tooltip_text(self.APPROVAL_QUESTION)
            self._preview_error_label.show()

        def _set_preview_error(self, error):
            if self._preview_error_label is None:
                return
            if error is None:
                self._preview_error_label.hide()
                return
            lines = [line for line in str(error).strip().splitlines() if line.strip()]
            message = "\n".join(lines[:3]) if lines else error.__class__.__name__
            self._preview_error_label.set_markup(
                "<span foreground='#c01c28'>{}</span>".format(GLib.markup_escape_text(message)))
            self._preview_error_label.set_tooltip_text(
                "Preview could not be rendered. Press Preview (CTRL+P) for the full error.")
            self._preview_error_label.show()

        def set_preview_image_from_file(self, path):
            """
            Set the preview image in the GUI, scaled to the text view's width
            :param path: the path of the image
            """

            self._pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
            self._preview_scroll_window.set_has_tooltip(False)
            self.update_preview_representation()

        def switch_preview_representation(self, widget=None, event=None):
            if event.button == 1: # left click only
                if event.type == Gdk.EventType._2BUTTON_PRESS:  # only double click
                    if self.preview_representation == "SCALE":
                        if self._preview_scroll_window.get_has_tooltip():
                            self.preview_representation = "SCROLL"
                    else:
                        if self._preview_scroll_window.get_has_tooltip():
                            self.preview_representation = "SCALE"
                    self.update_preview_representation()

        def update_preview_representation(self):

            max_preview_height = 150

            textview_width = self._source_view.get_allocation().width
            image_width = self._pixbuf.get_width()
            image_height = self._pixbuf.get_height()

            def set_scaled_preview():
                scale = 1
                if image_width > textview_width:
                    scale = min(scale, (textview_width * 1.0 / image_width))

                if image_height > max_preview_height:
                    scale = min(scale, (max_preview_height * 1.0 / image_height))

                pixbuf = self._pixbuf
                if scale != 1:
                    pixbuf = self._pixbuf.scale_simple(max(1, int(image_width * scale)), max(1, int(image_height * scale)),
                                                                                  GdkPixbuf.InterpType.BILINEAR)
                    self._preview_scroll_window.set_tooltip_text("Double click: scale to original size")

                self._preview.set_from_pixbuf(pixbuf)
                self._preview.set_size_request(pixbuf.get_width(), pixbuf.get_height())

                return image_height

            def set_scroll_preview():

                self._preview.set_size_request(image_width, image_height)

                scroll_bar_width = 30

                desired_preview_area_height = image_height
                if image_width + scroll_bar_width >= textview_width:
                    desired_preview_area_height += scroll_bar_width

                if desired_preview_area_height>max_preview_height or image_width > textview_width:
                    self._preview_scroll_window.set_tooltip_text("Double click: scale to fit window")

                self._preview.set_from_pixbuf(self._pixbuf)
                self._preview.set_size_request(image_width, image_height)
                return desired_preview_area_height

            if self.preview_representation == "SCROLL":
                desired_preview_area_height = set_scroll_preview()
            else:
                desired_preview_area_height = set_scaled_preview()

            self._preview_scroll_window.set_size_request(-1, min(desired_preview_area_height, max_preview_height))
            self._preview_scroll_window.show()

        # ---------- create view window
        def create_buttons(self):
            """Creates and connects the Save, Cancel and Preview buttons"""

            spacing = 0

            button_box = Gtk.HButtonBox()

            button_box.set_border_width(5)
            button_box.set_layout(Gtk.ButtonBoxStyle.EDGE)
            button_box.set_spacing(spacing)

            self._cancel_button = Gtk.Button(stock=Gtk.STOCK_CANCEL)
            self._cancel_button.set_tooltip_text("Don't save changes (ESC)")
            button_box.add(self._cancel_button)

            self._preview_button = Gtk.Button(label="Preview")
            self._preview_button.set_tooltip_text("Show/ update preview now (CTRL+P). "
                                                  "With View > Live Preview on, it also updates as you type.")
            button_box.add(self._preview_button)

            self._ok_button = Gtk.Button(stock=Gtk.STOCK_SAVE)
            self._ok_button.set_tooltip_text("Update or create new LaTeX output (CTRL+RETURN)")
            button_box.add(self._ok_button)

            self._cancel_button.connect("clicked", self.cb_cancel)
            self._ok_button.connect("clicked", self.cb_ok)
            self._preview_button.connect('clicked', self.update_preview)

            self._texcmd_cbox.connect("changed", self.cb_compiler_changed)
            self.cb_compiler_changed(self._texcmd_cbox)

            return button_box

        def clear_preamble(self, _=None):
            """
            Clear the preamble file setting
            """
            if self.using_tex:
                self.preamble_file = "default_packages.tex"
            else:
                self.preamble_file = "default_preamble_typst.typ"
            self.set_preamble()

        def set_preamble(self):
            if hasattr(Gtk, 'FileChooserButton'):
                file_path = os.path.abspath(self.preamble_file)
                self._preamble_widget.set_filename(file_path)
            else:
                self._preamble_widget.set_text(self._preamble_widget.set_filename(self.preamble_file))

        def reset_scale_factor(self, _=None):
            self._scale_adj.set_value(self.current_scale_factor)

        def use_global_scale_factor(self, _=None):
            self._scale_adj.set_value(self.global_scale_factor)

        # ---------- Create main window
        def create_window(self):
            """
            Set up the window with all its widgets

            :return: the created window
            """
            window = Gtk.Window()
            window.type = Gtk.WindowType.TOPLEVEL
            window.set_border_width(2)
            window.set_title('{} {}'.format(WINDOW_TITLE, self.textext_version))

            # File chooser and Scale Adjustment
            if hasattr(Gtk, 'FileChooserButton'):
                self._preamble_widget = Gtk.FileChooserButton("...")
                self._preamble_widget.set_action(Gtk.FileChooserAction.OPEN)
            else:
                self._preamble_widget = Gtk.Entry()

            self.set_preamble()

            # --- Preamble file ---
            self._preamble_delete_btn = Gtk.Button(label="Clear")
            self._preamble_delete_btn.connect('clicked', self.clear_preamble)
            self._preamble_delete_btn.set_tooltip_text("Clear the preamble file setting")

            preamble_frame = Gtk.Frame()
            preamble_frame.set_label("Preamble File")
            preamble_box = Gtk.HBox(homogeneous=False, spacing=0)
            preamble_frame.add(preamble_box)
            preamble_box.pack_start(self._preamble_widget, True, True, 5)
            preamble_box.pack_start(self._preamble_delete_btn, False, False, 5)
            preamble_box.set_border_width(3)

            # --- Tex command ---
            texcmd_frame = Gtk.Frame()
            texcmd_frame.set_label("Command")
            texcmd_box = Gtk.HBox(homogeneous=False, spacing=0)
            texcmd_frame.add(texcmd_box)
            texcmd_box.set_border_width(3)

            tex_command_store = Gtk.ListStore(str)
            for tex_command in self.TEX_COMMANDS:
                tex_command_store.append([tex_command])

            self._texcmd_cbox = Gtk.ComboBox.new_with_model(tex_command_store)
            renderer_text = Gtk.CellRendererText()
            self._texcmd_cbox.pack_start(renderer_text, True)
            self._texcmd_cbox.add_attribute(renderer_text, "text", 0)

            self._texcmd_cbox.set_active(self.TEX_COMMANDS.index(self.current_texcmd))
            self._texcmd_cbox.set_tooltip_text("Command used for compiling.")
            texcmd_box.pack_start(self._texcmd_cbox, True, True, 5)

            # --- textext-improved: math mode ---
            self._math_mode_cbox = Gtk.ComboBoxText()
            for label in ("Off", "Inline $…$", "Display"):
                self._math_mode_cbox.append_text(label)
            self._math_mode_cbox.set_active(mathmode.MATH_MODES.index(mathmode.normalize_mode(self.current_math_mode)))
            self._math_mode_cbox.set_tooltip_text(
                "Wrap the text in math mode when it has no $, \\( or \\[ of its own, so you don't have to "
                "type them. Inline: $…$. Display: $\\displaystyle …$. Off: text is compiled as typed. "
                "Saved with each node; new nodes use the last choice.")
            self._math_mode_cbox.connect("changed", self.cb_math_mode_changed)
            math_label = Gtk.Label(label="Math:")
            texcmd_box.pack_start(math_label, False, False, 2)
            texcmd_box.pack_start(self._math_mode_cbox, False, False, 5)

            # --- Scaling ---
            scale_frame = Gtk.Frame()
            scale_frame.set_label("Scale Factor")
            scale_box = Gtk.HBox(homogeneous=False, spacing=0)
            scale_box.set_border_width(3)
            scale_frame.add(scale_box)
            self._scale_adj = Gtk.Adjustment(lower=0.001, upper=180, step_incr=0.001, page_incr=1)
            self._scale = Gtk.SpinButton()
            self._scale.set_adjustment(self._scale_adj)
            self._scale.set_digits(3)
            self._scale_adj.set_value(self.scale_factor_after_loading())
            self._scale.set_tooltip_text("Change the scale of the LaTeX output")

            # We need buttons with custom labels and stock icons, so we make some
            reset_scale = self.current_scale_factor if self.current_scale_factor else self.global_scale_factor
            scale_reset_button = Gtk.Button.new_from_icon_name('edit-undo', Gtk.IconSize.BUTTON)
            scale_reset_button.set_label('Reset ({0:.3f})'.format(reset_scale))
            scale_reset_button.set_always_show_image(True)
            scale_reset_button.set_tooltip_text(
                "Set scale factor to the value this node has been created with ({0:.3f})".format(reset_scale))
            scale_reset_button.connect('clicked', self.reset_scale_factor)
            if self.text == "":
                scale_reset_button.set_sensitive(False)

            scale_global_button = Gtk.Button.new_from_icon_name('edit-copy', Gtk.IconSize.BUTTON)
            scale_global_button.set_label('As previous ({0:.3f})'.format(self.global_scale_factor))
            scale_global_button.set_always_show_image(True)
            scale_global_button.set_tooltip_text(
                "Set scale factor to the value of the previously edited node in Inkscape ({0:.3f})".format(
                    self.global_scale_factor))
            scale_global_button.connect('clicked', self.use_global_scale_factor)

            scale_box.pack_start(self._scale, True, True, 2)
            scale_box.pack_start(scale_reset_button, False, False, 2)
            scale_box.pack_start(scale_global_button, False, False, 2)

            # --- Alignment box ---
            alignment_frame = Gtk.Frame()
            alignment_frame.set_label("Alignment")
            alignment_box = Gtk.HBox(homogeneous=False, spacing=0)
            alignment_box.set_border_width(3)
            alignment_frame.add(alignment_box)

            liststore = Gtk.ListStore(GdkPixbuf.Pixbuf)
            for a in self.ALIGNMENT_LABELS:
                args = tuple(a.split(" "))
                path = os.path.join(os.path.dirname(__file__), "icons", "alignment-%s-%s.svg.png" % args)
                assert os.path.exists(path)
                liststore.append([GdkPixbuf.Pixbuf.new_from_file(path)])

            self._alignment_combobox = Gtk.ComboBox()

            cell = Gtk.CellRendererPixbuf()
            self._alignment_combobox.pack_start(cell, True)
            self._alignment_combobox.add_attribute(cell, 'pixbuf', 0)
            self._alignment_combobox.set_model(liststore)
            self._alignment_combobox.set_wrap_width(3)
            self._alignment_combobox.set_active(self.ALIGNMENT_LABELS.index(self.current_alignment))
            self._alignment_combobox.set_tooltip_text("Set alignment anchor position")
            if self.text == "":
                self._alignment_combobox.set_sensitive(False)

            alignment_box.pack_start(self._alignment_combobox, True, True, 2)

            # --- Scale, alignment and advanced settings together in one "line"
            scale_align_hbox = Gtk.HBox(homogeneous=False, spacing=0)
            scale_align_hbox.pack_start(scale_frame, False, False, 5)
            scale_align_hbox.pack_start(alignment_frame, True, True, 5)

            # --- TeX code window ---
            # Scrolling Window with Source View inside
            scroll_window = Gtk.ScrolledWindow()
            scroll_window.set_shadow_type(Gtk.ShadowType.IN)

            if GtkSource is not None:
                # Source code view
                text_buffer = GtkSource.Buffer()

                # set LaTeX as highlighting language, so that pasted text is also highlighted as such
                lang_manager = GtkSource.LanguageManager()
                latex_language = lang_manager.get_language("latex")
                text_buffer.set_language(latex_language)

                source_view = GtkSource.View.new_with_buffer(text_buffer)
            else:
                # normal text view
                text_buffer = Gtk.TextBuffer()
                source_view = Gtk.TextView()
                source_view.set_buffer(text_buffer)

            self._source_buffer = text_buffer
            self._source_view = source_view
            self._source_buffer.set_text(self.text)
            self._source_view.set_size_request(-1, 150)

            scroll_window.add(self._source_view)
            set_monospace_font(self._source_view, self.DEFAULT_FONTSIZE)

            # textext-improved: LaTeX auto-completion
            if LatexCompletionProvider is not None:
                try:
                    completion = self._source_view.get_completion()
                    self._completion_provider = LatexCompletionProvider(self)
                    completion.add_provider(self._completion_provider)
                    completion.set_property("show-headers", False)
                    completion.set_property("show-icons", False)
                    completion.set_property("remember-info-visibility", True)
                    completion.set_property("auto-complete-delay", 150)
                    completion.connect("show", lambda *_: setattr(self, "_completion_visible", True))
                    completion.connect("hide", lambda *_: setattr(self, "_completion_visible", False))
                    if not self._gui_config.get("autocomplete", self.DEFAULT_AUTOCOMPLETE):
                        completion.block_interactive()
                except Exception:
                    self._completion_provider = None

            # Action group and UI manager
            ui_manager = Gtk.UIManager()
            accel_group = ui_manager.get_accel_group()
            window.add_accel_group(accel_group)
            ui_manager.add_ui_from_string(self._view_ui_description)

            action_group = Gtk.ActionGroup('ViewActions')
            action_group.add_actions(self._view_actions, source_view)
            action_group.add_actions(self.buffer_actions, text_buffer)
            action_group.add_radio_actions(self._new_node_content_actions, -1, self.new_node_content_cb, source_view)
            action_group.add_radio_actions(self._close_shortcut_actions, -1, self.close_shortcut_cb, source_view)
            action_group.add_radio_actions(self._font_size_actions, -1, self.font_size_cb, source_view)
            action_group.add_toggle_actions(self._confirm_close_action, source_view)
            action_group.add_toggle_actions(self._word_wrap_action, source_view)
            action_group.add_toggle_actions(self._preview_white_background_action, source_view)
            action_group.add_toggle_actions(self._live_preview_action, source_view)
            if GtkSource is not None:
                action_group.add_toggle_actions(self._autocomplete_action, source_view)
            if GtkSource is not None:
                action_group.add_toggle_actions(self._toggle_actions, source_view)
                action_group.add_radio_actions(self._radio_actions, -1, self.tabs_toggled_cb, source_view)
            ui_manager.insert_action_group(action_group, 0)

            # Menu
            menu = ui_manager.get_widget('/MainMenu')

            # Cursor position label
            self.pos_label = Gtk.Label()
            self.pos_label.set_text('Position')

            # latex preview
            self._preview = Gtk.Image()
            self._preview_scroll_window = Gtk.ScrolledWindow()
            self._preview_scroll_window.set_shadow_type(Gtk.ShadowType.NONE)
            self._preview_scroll_window.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            preview_viewport = Gtk.Viewport()
            preview_viewport.set_shadow_type(Gtk.ShadowType.NONE)
            preview_viewport.add(self._preview)
            self._preview_scroll_window.add(preview_viewport)

            preview_event_box = Gtk.EventBox()
            preview_event_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)

            preview_event_box.connect('button-press-event', self.switch_preview_representation)
            preview_event_box.add(self._preview_scroll_window)

            # textext-improved: one-line error under the live preview
            self._preview_error_label = Gtk.Label()
            self._preview_error_label.set_line_wrap(True)
            self._preview_error_label.set_xalign(0.0)
            self._preview_error_label.set_selectable(True)

            # Vertical Layout
            vbox = Gtk.VBox(False, 4)
            window.add(vbox)

            vbox.pack_start(menu, False, False, 0)

            hbox_texcmd_preamble = Gtk.HBox(True, 0)

            hbox_texcmd_preamble.pack_start(texcmd_frame, True, True, 5)
            hbox_texcmd_preamble.pack_start(preamble_frame, True, True, 5)

            vbox.pack_start(hbox_texcmd_preamble, False, False, 0)
            vbox.pack_start(scale_align_hbox, False, False, 0)

            vbox.pack_start(scroll_window, True, True, 0)
            vbox.pack_start(self.pos_label, False, False, 0)
            vbox.pack_start(preview_event_box, False, False, 0)
            vbox.pack_start(self._preview_error_label, False, False, 2)
            buttons_row = self.create_buttons()
            vbox.pack_start(buttons_row, False, False, 0)

            vbox.show_all()

            # ToDo: Currently this seems to do nothing?
            self._same_height_objects = [
                preamble_frame,
                texcmd_frame,
                scale_align_hbox
            ]

            self._preview_scroll_window.hide()
            self._preview_error_label.hide()

            # preselect menu check items
            groups = ui_manager.get_action_groups()
            # retrieve the view action group at position 0 in the list
            action_group = groups[0]
            font_size_value = self._gui_config.get("font_size", self.DEFAULT_FONTSIZE)
            action = action_group.get_action('FontSize{}'.format(font_size_value))
            action.set_active(True)
            action = action_group.get_action('WordWrap')
            action.set_active(self._gui_config.get("word_wrap", self.DEFAULT_WORDWRAP))
            new_node_content_value = self._gui_config.get("new_node_content", self.DEFAULT_NEW_NODE_CONTENT)
            action = action_group.get_action('NewNodeContent{}'.format(new_node_content_value))
            action.set_active(True)
            close_shortcut_value = self._gui_config.get("close_shortcut", self.DEFAULT_CLOSE_SHORTCUT)
            action = action_group.get_action('CloseShortcut{}'.format(close_shortcut_value))
            action.set_active(True)
            action = action_group.get_action('ConfirmClose')
            action.set_active(self._gui_config.get("confirm_close", self.DEFAULT_CONFIRM_CLOSE))
            action = action_group.get_action('WhitePreviewBackground')
            action.set_active(self._gui_config.get("white_preview_background", self.DEFAULT_PREVIEW_WHITE_BACKGROUND))
            action = action_group.get_action('LivePreview')
            action.set_active(self._gui_config.get("live_preview", self.DEFAULT_LIVE_PREVIEW))
            if GtkSource is not None:
                action = action_group.get_action('AutoComplete')
                action.set_active(self._gui_config.get("autocomplete", self.DEFAULT_AUTOCOMPLETE))
            if GtkSource is not None:
                action = action_group.get_action('ShowNumbers')
                action.set_active(self._gui_config.get("line_numbers", self.DEFAULT_SHOWLINENUMBERS))
                action = action_group.get_action('AutoIndent')
                action.set_active(self._gui_config.get("auto_indent", self.DEFAULT_AUTOINDENT))
                action = action_group.get_action('InsertSpaces')
                action.set_active(self._gui_config.get("insert_spaces", self.DEFAULT_INSERTSPACES))
                action = action_group.get_action('TabsWidth%d' % self._gui_config.get("tab_width", self.DEFAULT_TABWIDTH))
                action.set_active(True)
                self._source_view.set_tab_width(action.get_current_value())  # <- Why is this explicit call necessary ??

            if self.text=="":
                if new_node_content_value=='InlineMath':
                    self.text="$$"
                    self._source_buffer.set_text(self.text)
                    iter = self._source_buffer.get_iter_at_offset(1)
                    self._source_buffer.place_cursor(iter)
                if new_node_content_value=='DisplayMath':
                    if self.current_texcmd == "typst":
                        self.text = "$  $"
                    else:
                        self.text = "$$$$"
                    self._source_buffer.set_text(self.text)
                    iter = self._source_buffer.get_iter_at_offset(2)
                    self._source_buffer.place_cursor(iter)

            # Connect event callbacks
            window.connect("key-press-event", self.cb_key_press)
            text_buffer.connect('changed', self.update_position_label, self, source_view)
            window.connect('delete-event', self.window_deleted_cb, source_view)
            text_buffer.connect('mark_set', self.move_cursor_cb, source_view)
            text_buffer.connect('changed', self.schedule_live_preview)
            if isinstance(self._preamble_widget, Gtk.FileChooser):
                self._preamble_widget.connect('file-set', self.schedule_live_preview)
            else:
                self._preamble_widget.connect('changed', self.schedule_live_preview)

            icon_sizes = [16, 32, 64, 128]
            icon_files = [os.path.join(
                os.path.dirname(__file__),
                "icons",
                "logo-{size}x{size}.png".format(size=size))
                for size in icon_sizes]
            icons = [GdkPixbuf.Pixbuf.new_from_file(path) for path in icon_files if os.path.isfile(path)]
            window.set_icon_list(icons)

            return window

        def ask(self, callback, preview_callback=None):
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", module="asktext")
                warnings.filterwarnings("ignore", category=DeprecationWarning)
                self.callback = callback
                self._preview_callback = preview_callback

                # create first window
                with SuppressStream():  # suppress GTK Warings printed directly to stderr in C++
                    window = self.create_window()
                window.set_default_size(500, 525)
                # textext-improved: open centred on Inkscape's window (and so on its monitor)
                self._place_over_inkscape(window)
                # Until commit 802d295e46877fd58842b61dbea4276372a2505d we called own normalize_ui_row_heights here with
                # bad hide/show/hide hack, see issue #114
                window.show()
                self._window = window
                self._window.set_focus(self._source_view)

                # textext-improved: bring the dialog to the front (macOS opens it behind Inkscape),
                # and render the preview of an existing node straight away
                GLib.idle_add(self._bring_to_front)
                GLib.timeout_add(300, self._bring_to_front)
                if self.buffer_text().strip():
                    self.schedule_live_preview(delay_ms=50)

                # main loop. textext-improved: C-level GTK/GLib warnings printed while the dialog runs
                # (more likely now that the preview renders in the background) would otherwise reach
                # stderr, which Inkscape shows as an "additional data from the script" popup.
                with SuppressStream():
                    Gtk.main()
                return self._gui_config

        @staticmethod
        def _place_over_inkscape(window):
            try:
                target = macos_front.find_window_bounds(pids=(os.getppid(),))
                if target is None:
                    return
                x, y, w, h = target["gdk"]
                monitor = Gdk.Display.get_default().get_monitor_at_point(int(x + w / 2), int(y + h / 2))
                area = monitor.get_workarea()
                default_w, default_h = window.get_default_size()
                natural = window.get_preferred_size()[1]
                size = (max(default_w, natural.width), max(default_h, natural.height))
                window.set_position(Gtk.WindowPosition.NONE)
                window.move(*macos_front.centered_position(target["gdk"], size,
                                                           (area.x, area.y, area.width, area.height)))
            except Exception:
                pass

        def _bring_to_front(self):
            try:
                macos_front.activate_current_process()
                self._window.set_keep_above(True)
                self._window.present()
                self._window.set_keep_above(False)
            except Exception:
                pass
            return False

        def show_error_dialog(self, title, message_text, exception):

            dialog = Gtk.Dialog(title=title, transient_for=self._window)
            dialog.set_default_size(450, 300)
            button = dialog.add_button(Gtk.STOCK_OK, Gtk.ResponseType.CLOSE)
            button.connect("clicked", lambda w, d=None: dialog.destroy())
            message_label = Gtk.Label()
            message_label.set_markup("<b>{message}</b>".format(message=message_text))
            message_label.set_justify(Gtk.Justification.LEFT )

            raw_output_box = Gtk.VBox()

            def add_section(header, text):

                text_view = Gtk.TextView()
                text_view.set_editable(False)
                text_view.set_left_margin(5)
                text_view.set_right_margin(5)
                text_view.set_wrap_mode(Gtk.WrapMode.WORD)
                text_view.get_buffer().set_text(text)
                text_view.show()

                scroll_window = Gtk.ScrolledWindow()
                scroll_window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
                scroll_window.set_shadow_type(Gtk.ShadowType.IN)
                scroll_window.set_min_content_height(150)
                scroll_window.add(text_view)
                scroll_window.show()

                if header is None:
                    dialog.vbox.pack_start(scroll_window, expand=True, fill=True, padding=5)
                    return

                expander = Gtk.Expander()

                def callback(event):
                    if expander.get_expanded():
                        desired_height = 20
                    else:
                        desired_height = 150
                    expander.set_size_request(-1, desired_height)

                expander.connect('activate', callback)
                expander.add(scroll_window)
                expander.show()

                expander.set_label(header)
                expander.set_use_markup(True)

                expander.set_size_request(20, -1)
                scroll_window.hide()

                dialog.vbox.pack_start(expander, expand=True, fill=True, padding=5)

            dialog.vbox.pack_start(message_label, expand=False, fill=True, padding=5)
            add_section(None, str(exception))
            dialog.vbox.pack_start(raw_output_box, expand=False, fill=True, padding=5)

            if isinstance(exception, TexTextCommandFailed):
                if exception.stdout:
                    add_section("Stdout: <small><i>(click to expand)</i></small>", exception.stdout.decode('utf-8'))
                if exception.stderr:
                    add_section("Stderr: <small><i>(click to expand)</i></small>", exception.stderr.decode('utf-8'))

            add_section("Traceback: <small><i>(click to expand)</i></small>", '\n'.join(traceback.format_exception(exception)))

            dialog.show_all()
            dialog.run()

    return AskTextGTKSource
