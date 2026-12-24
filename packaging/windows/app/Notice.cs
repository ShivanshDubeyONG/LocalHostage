// What the window shows while there is no dashboard in it: a title, a sentence, and what can be done.
using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

class Choice
{
    public readonly string Text;
    public readonly EventHandler Do;
    public Choice(string text, EventHandler action) { Text = text; Do = action; }
}

class Notice : TableLayoutPanel
{
    readonly Label title = new Label(), detail = new Label();
    readonly FlowLayoutPanel choices = new FlowLayoutPanel();
    readonly Color paper, olive;

    public Notice(Color paper, Color olive)
    {
        this.paper = paper;
        this.olive = olive;
        ColumnCount = 1;
        RowCount = 6;
        RowStyles.Add(new RowStyle(SizeType.Percent, 42));
        for (int i = 0; i < 4; i++) RowStyles.Add(new RowStyle(SizeType.AutoSize));
        RowStyles.Add(new RowStyle(SizeType.Percent, 58));
        ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        PictureBox mark = new PictureBox { Image = Mark(), SizeMode = PictureBoxSizeMode.Zoom, Size = new Size(LogicalToDeviceUnits(64), LogicalToDeviceUnits(64)), Anchor = AnchorStyles.None };
        title.Font = new Font("Bahnschrift SemiBold Condensed", 26f);
        detail.Font = new Font("Segoe UI", 11.5f);
        detail.MaximumSize = new Size(LogicalToDeviceUnits(520), 0);
        foreach (Label label in new[] { title, detail })
        {
            label.AutoSize = true;
            label.Anchor = AnchorStyles.None;
            label.ForeColor = olive;
            label.TextAlign = ContentAlignment.MiddleCenter;
            label.UseMnemonic = false;
        }
        title.Margin = new Padding(8, 14, 8, 6);
        choices.AutoSize = true;
        choices.Anchor = AnchorStyles.None;
        choices.Margin = new Padding(0, 22, 0, 0);
        Controls.Add(mark, 0, 1);
        Controls.Add(title, 0, 2);
        Controls.Add(detail, 0, 3);
        Controls.Add(choices, 0, 4);
    }

    // The largest picture of the icon, a PNG at its end. The Icon class of .NET cannot draw it.
    static Image Mark()
    {
        using (Stream stream = typeof(Notice).Assembly.GetManifestResourceStream("LocalHostage.ico"))
        {
            byte[] icon = new BinaryReader(stream).ReadBytes((int)stream.Length);
            int at = BitConverter.ToInt32(icon, 6 + 16 * (icon[4] - 1) + 12);
            return Image.FromStream(new MemoryStream(icon, at, icon.Length - at));
        }
    }

    public void Say(string head, string text, params Choice[] options)
    {
        title.Text = head;
        detail.Text = text;
        while (choices.Controls.Count > 0) choices.Controls[0].Dispose();
        foreach (Choice option in options)
        {
            bool main = choices.Controls.Count == 0;
            Button button = new Button { Text = option.Text, AutoSize = true, FlatStyle = FlatStyle.Flat, Font = new Font("Segoe UI Semibold", 10.5f), Cursor = Cursors.Hand,
                BackColor = main ? olive : paper, ForeColor = main ? Color.FromArgb(0xf0, 0xf2, 0xe4) : olive, Padding = new Padding(10, 5, 10, 5), Margin = new Padding(6) };
            button.FlatAppearance.BorderColor = olive;
            button.Click += option.Do;
            choices.Controls.Add(button);
            if (main) button.Select();
        }
    }
}
