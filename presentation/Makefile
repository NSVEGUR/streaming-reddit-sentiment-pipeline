MAIN = main

.PHONY: all clean

all:
	latexmk -pdf -pdflatex="pdflatex -shell-escape" -bibtex $(MAIN).tex

clean:
	latexmk -C $(MAIN).tex
	rm -f $(MAIN).bbl $(MAIN).bcf $(MAIN).run.xml $(MAIN).nav $(MAIN).snm
